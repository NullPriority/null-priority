from __future__ import annotations
from quorune.rules.capabilities import read_capability_registry_document

import copy
from dataclasses import FrozenInstanceError, replace
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from common import ROOT, keep_all, make_session, load_fixture_decks
from quorune.attachment_references import AttachmentReferenceKind
from quorune.carddb import CardDatabase, CardRecord
from quorune import damage_results, tap_state
from quorune.compiler.regeneration_templates import (
    fixed_regeneration_effect_template,
    self_regeneration_effect_template,
)
from quorune.compiler.affected_player_discard_templates import (
    fixed_affected_player_discard_effect_template,
)
from quorune.compiler.destruction_templates import (
    mass_destruction_effect_template,
    targeted_destruction_effect_template,
)
from quorune.destruction import (
    commit_destruction_plan,
    DestructionCause,
    DestructionDisposition,
    DestructionError,
    destroy_permanent_refs,
    prepare_destructions,
    request_for_card,
)
from quorune.model import CardInstance, StackItem
from quorune.projection import StateProjector
from quorune.oracle_ir import (
    compile_oracle_card,
    generated_programs,
    register_generated_programs,
)
from quorune.permanent_exile import exile_permanent
from quorune.record import (
    authoritative_state_hash,
    checkpoint_envelope,
    replay_record,
)
from quorune.regeneration import create_regeneration_shield
from quorune.rules.capabilities import (
    capability_dependencies_for_node,
    CapabilityRegistry,
    load_default_capability_registry,
)
from quorune.rules.node_capability_shapes import (
    self_regeneration_node_capabilities,
)
from quorune.semantic_runtime.context import (
    ReadOnlyHandlerContext,
    ReadOnlyRulesQuery,
    SemanticNodeError,
    SemanticSourceContext,
)
from quorune.semantic_runtime.destruction_handlers import (
    DestroyPermanentHandler,
    DestroyPermanentSetHandler,
)
from quorune.semantic_runtime.intents import (
    CreateRegenerationShieldIntent,
    DestroyPermanentIntent,
)
from quorune.semantic_runtime.regeneration_handlers import (
    CreateRegenerationShieldHandler,
)
from scripts.build_test_database import build_fixture_database


REGISTRY_PATH = ROOT / "quorune" / "rules" / "capability-registry.json"


def focused_card_database(directory: str) -> CardDatabase:
    database = Path(directory) / "regeneration-rules.sqlite3"
    build_fixture_database(
        [
            ROOT / "tests" / "fixtures" / "scryfall-exact-lists.json",
            ROOT / "tests" / "fixtures" / "regeneration-cards.json",
        ],
        database,
    )
    return CardDatabase(database)


class RegenerationCompilerTests(unittest.TestCase):
    def test_skithiryx_shortened_legendary_name_binds_the_original_battlefield_source(self):
        source = self.db.lookup("Skithiryx, the Blight Dragon", fuzzy=False)
        options = {"capability_registry": self.capabilities, "capability_profile": "commander_review"}
        ir = compile_oracle_card(source, **options)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        node, = (node for face in ir.faces for node in face.nodes if node.template_id == "regenerate-named-source-v1")
        self.assertEqual(({"op": "regenerate", "card": "$source.zone_object"},), tuple(node.effects))
        self.assertIsNone(node.target_schema)
        self.assertIn("permanent.regeneration.self_activation", node.capability_dependencies)
        neighbor = replace(source, oracle_text=source.oracle_text.replace("Regenerate Skithiryx.", "Regenerate the Blight Dragon."))
        self.assertNotEqual("exact", compile_oracle_card(neighbor, **options).status)

    def test_self_permanent_regeneration_reuses_source_identity_without_a_target(self):
        text='{2}: Regenerate this permanent.'
        record=replace(self.record,oracle_text=text)
        ir=compile_oracle_card(record,capability_registry=self.capabilities,capability_profile='commander_review')
        self.assertEqual('exact',ir.status,ir.material_residuals)
        node=ir.faces[0].nodes[0]
        self.assertEqual(({'op':'regenerate','card':'$source.zone_object'},),node.effects)
        self.assertIsNone(node.target_schema)
        self.assertEqual(('permanent.regeneration.self_activation',),node.capability_dependencies)

    @classmethod
    def setUpClass(cls):
        cls.capabilities = load_default_capability_registry()
        cls.registry_value = read_capability_registry_document(REGISTRY_PATH)
        cls.temporary = tempfile.TemporaryDirectory()
        cls.db = focused_card_database(cls.temporary.name)
        cls.record = cls.db.lookup("Drudge Skeletons")
        cls.fixed_records = {
            name: cls.db.lookup(name)
            for name in (
                "Death Ward",
                "Metallurgeon",
                "Gaea's Embrace",
                "Terminate",
                "Wrath of God",
            )
        }

    @classmethod
    def tearDownClass(cls):
        cls.db.close()
        cls.temporary.cleanup()

    def test_exact_self_regeneration_compiles_and_harvests_frontier(self):
        ir = compile_oracle_card(
            self.record,
            capability_registry=self.capabilities,
            capability_profile="commander_review",
        )
        node = next(
            node
            for face in ir.faces
            for node in face.nodes
            if node.template_id == "regenerate-this-creature-v1"
        )
        self.assertEqual("exact", ir.status)
        self.assertEqual("activated_ability", node.kind)
        self.assertEqual(1, node.span.line)
        self.assertEqual(
            node.text,
            self.record.oracle_text[node.span.start : node.span.end],
        )
        self.assertEqual(
            ({"op": "regenerate", "card": "$source.zone_object"},),
            node.effects,
        )
        self.assertEqual(
            ("permanent.regeneration.self_activation",),
            node.capability_dependencies,
        )
        self.assertEqual(1, node.cost["mana"]["B"])
        program = next(
            program
            for program in generated_programs(
                self.db,
                self.record,
                trust_level="trusted",
                capability_registry=self.capabilities,
                capability_profile="commander_review",
            )
            if program.provenance.get("template_id")
            == "regenerate-this-creature-v1"
        )
        self.assertTrue(program.capability_closure["trusted"])
        self.assertFalse(program.requires_arbiter)

    def test_exact_fixed_regeneration_and_prohibition_grammar_compiles(self):
        expectations = {
            "Death Ward": (
                "regenerate-target-creature-v1",
                "permanent.regeneration.fixed_effect",
            ),
            "Metallurgeon": (
                "regenerate-target-artifact-v1",
                "permanent.regeneration.fixed_effect",
            ),
            "Gaea's Embrace": (
                "regenerate-attached-enchanted-creature-v1",
                "permanent.regeneration.fixed_effect",
            ),
            "Terminate": (
                "destroy-target-creature-regeneration-prohibited-v1",
                "permanent.destroy.regeneration_prohibition",
            ),
            "Wrath of God": (
                "destroy-fixed-set-",
                "permanent.destroy.regeneration_prohibition",
            ),
        }
        for name, (template_fragment, capability) in expectations.items():
            with self.subTest(name=name):
                ir = compile_oracle_card(
                    self.fixed_records[name],
                    capability_registry=self.capabilities,
                    capability_profile="commander_review",
                )
                self.assertEqual("exact", ir.status, ir.material_residuals)
                matching = tuple(
                    node
                    for face in ir.faces
                    for node in face.nodes
                    if template_fragment in node.template_id
                )
                self.assertEqual(1, len(matching))
                self.assertIn(capability, matching[0].capability_dependencies)

        for text, type_line, kind in (
            (
                "When this creature enters, regenerate target creature.",
                "Creature — Test",
                "triggered_ability",
            ),
            (
                "Choose one —\n"
                "• Regenerate target creature.\n"
                "• Destroy target creature.",
                "Instant",
                "spell_ability",
            ),
        ):
            with self.subTest(context=kind):
                ir = compile_oracle_card(
                    replace(
                        self.fixed_records["Death Ward"],
                        name="Regeneration Context Fixture",
                        oracle_text=text,
                        type_line=type_line,
                        keywords=(),
                        faces=(),
                    ),
                    capability_registry=self.capabilities,
                    capability_profile="commander_review",
                )
                self.assertEqual("exact", ir.status, ir.material_residuals)
                node = ir.faces[0].nodes[0]
                self.assertEqual(kind, node.kind)
                self.assertIn(
                    "permanent.regeneration.fixed_effect",
                    node.capability_dependencies,
                )

    def test_fixed_regeneration_handler_resolves_source_and_other_object_identity(self):
        context = ReadOnlyHandlerContext(
            actor="A",
            default_reason="regeneration fixture",
            query=ReadOnlyRulesQuery(
                seats=("A", "B", "C", "D"),
                active_seats=("A", "B", "C", "D"),
                apnap_order=("B", "C", "D", "A"),
            ),
            source=SemanticSourceContext(
                stack_ref="S-regenerate",
                object_id="fixture:regenerator",
                logical_object_id="logical:regenerator:1",
                card_ref="A-regenerator",
            ),
        )
        handler = CreateRegenerationShieldHandler()
        plan = handler.lower(
            {"op": "regenerate", "card": "A-regenerator"},
            context,
        )
        self.assertEqual(2, handler.schema_version)
        self.assertEqual("generic.create-regeneration-shield.v2", plan.handler_id)
        self.assertEqual(
            (
                CreateRegenerationShieldIntent(
                    actor="A",
                    object_ref="A-regenerator",
                    logical_object_id="logical:regenerator:1",
                    reason="regeneration fixture",
                ),
            ),
            plan.intents,
        )
        with self.assertRaises(FrozenInstanceError):
            plan.intents[0].reason = "mutated"  # type: ignore[misc]
        for malformed in (
            {"op": "regenerate", "card": ""},
            {"op": "regenerate", "card": "A-regenerator", "reason": 4},
            {"op": "regenerate", "card": "A-regenerator", "future": True},
            {
                "op": "regenerate",
                "card": "A-regenerator",
                "_replacement_selections": ["replacement-a"],
            },
        ):
            with self.subTest(effect=malformed):
                with self.assertRaises(SemanticNodeError):
                    handler.lower(malformed, context)
        mismatched = replace(
            context,
            source=replace(context.source, card_ref="A-other"),
        )
        target_plan = handler.lower(
            {"op": "regenerate", "card": "A-regenerator"},
            mismatched,
        )
        self.assertIsNone(target_plan.intents[0].logical_object_id)

    def test_unsupported_regeneration_grammar_remains_residual(self):
        variants = (
            "{B}: Regenerate this creature",
            "{B}: Regenerate that permanent.",
            "{B}: Regenerate another creature.",
            "{B}: Regenerate target Elf with power equal to the number of cards in your hand.",
            "{B}: Regenerate two target creatures.",
            "{B}: Regenerate this creature twice.",
            "{B}: Regenerate this creature only if it attacked this turn.",
        )
        for text in variants:
            with self.subTest(text=text):
                effect = text.split(":", 1)[-1].strip()
                self.assertIsNone(self_regeneration_effect_template(effect))
                self.assertIsNone(
                    fixed_regeneration_effect_template(
                        effect,
                        card_name=self.record.name,
                        source_is_permanent=True,
                    )
                )
                ir = compile_oracle_card(
                    replace(self.record, oracle_text=text),
                    capability_registry=self.capabilities,
                    capability_profile="commander_review",
                )
                self.assertNotEqual("exact", ir.status)
                self.assertTrue(ir.material_residuals)

        static_ir = compile_oracle_card(
            replace(self.record, oracle_text="Regenerate this creature."),
            capability_registry=self.capabilities,
            capability_profile="commander_review",
        )
        self.assertNotEqual("exact", static_ir.status)
        self.assertTrue(static_ir.material_residuals)

    def test_regeneration_shape_and_dependency_mutants_fail_closed(self):
        effect = ({"op": "regenerate", "card": "$source.zone_object"},)
        self.assertEqual(
            ("permanent.regeneration.self_activation",),
            self_regeneration_node_capabilities(
                effects=effect,
                target_schema=None,
                mechanic_ids=("regenerate",),
            ),
        )
        fixed = fixed_regeneration_effect_template(
            "Regenerate target creature.",
            card_name="Death Ward",
            source_is_permanent=False,
        )
        self.assertIsNotNone(fixed)
        assert fixed is not None
        self.assertEqual(
            {
                "permanent.regeneration.fixed_effect",
                "permanent.regeneration.self_activation",
                "target.revalidate_resolution",
            },
            set(
                capability_dependencies_for_node(
                    effects=fixed.effects,
                    target_schema=fixed.target_schema,
                    mechanic_ids=fixed.mechanics,
                )
            ),
        )
        attached = fixed_regeneration_effect_template(
            "Regenerate enchanted creature.",
            card_name="Gaea's Embrace",
            source_is_permanent=True,
            source_attachment_relation=AttachmentReferenceKind.ENCHANTED,
        )
        self.assertIsNotNone(attached)
        assert attached is not None
        self.assertEqual(
            {
                "permanent.regeneration.fixed_effect",
                "permanent.regeneration.self_activation",
                "attachment.reference.current_or_lki",
            },
            set(
                capability_dependencies_for_node(
                    effects=attached.effects,
                    target_schema=None,
                    mechanic_ids=attached.mechanics,
                )
            ),
        )
        for effects, target_schema, mechanics in (
            (({**effect[0], "future": True},), None, ("regenerate",)),
            (({"op": "regenerate", "card": "$source"},), None, ("regenerate",)),
            (effect, {"count": 1}, ("regenerate",)),
            (effect, None, ("regenerate", "destroy")),
        ):
            with self.subTest(effects=effects):
                self.assertEqual(
                    (),
                    self_regeneration_node_capabilities(
                        effects=effects,
                        target_schema=target_schema,
                        mechanic_ids=mechanics,
                    ),
                )

        def assert_exact(registry):
            result = compile_oracle_card(
                self.record,
                capability_registry=registry,
                capability_profile="commander_review",
            )
            self.assertEqual("exact", result.status)

        assert_exact(self.capabilities)
        with patch(
            "quorune.oracle_ir.fixed_regeneration_effect_template",
            return_value=None,
        ):
            with self.assertRaises(AssertionError):
                assert_exact(self.capabilities)

        value = json.loads(json.dumps(self.registry_value))
        dependency = next(
            row
            for row in value["capabilities"]
            if row["id"] == "permanent.destroy.effect"
        )
        dependency["status"] = "blocked"
        dependency["blockers"] = ["test mutation"]
        blocked = compile_oracle_card(
            self.record,
            capability_registry=CapabilityRegistry(value),
            capability_profile="commander_review",
        )
        self.assertNotEqual("exact", blocked.status)
        self.assertTrue(
            any(
                "permanent.destroy.effect" in blocker
                for residual in blocked.material_residuals
                for blocker in residual.blockers
            )
        )

    def test_regeneration_prohibition_shape_and_intent_mutants_fail_closed(self):
        direct = targeted_destruction_effect_template(
            "Destroy target creature. It can't be regenerated."
        )
        mass = mass_destruction_effect_template(
            "Destroy all creatures. They can't be regenerated."
        )
        self.assertIsNotNone(direct)
        self.assertIsNotNone(mass)
        assert direct is not None and mass is not None
        for template, expected_owner in (
            (direct, "permanent.destroy.effect"),
            (mass, "permanent.destroy.fixed_set"),
        ):
            with self.subTest(owner=expected_owner):
                self.assertTrue(
                    {
                        expected_owner,
                        "permanent.destroy.regeneration_prohibition",
                    }.issubset(
                        capability_dependencies_for_node(
                            effects=template.effects,
                            target_schema=template.target_schema,
                            mechanic_ids=template.mechanics,
                        )
                    )
                )
                malformed = dict(template.effects[0])
                malformed["regeneration_prohibited"] = False
                self.assertFalse(
                    capability_dependencies_for_node(
                        effects=(malformed,),
                        target_schema=template.target_schema,
                        mechanic_ids=template.mechanics,
                    )
                )

        context = ReadOnlyHandlerContext(
            actor="A",
            default_reason="prohibition fixture",
            query=ReadOnlyRulesQuery(
                seats=("A", "B"),
                active_seats=("A", "B"),
                apnap_order=("A", "B"),
            ),
        )
        direct_plan = DestroyPermanentHandler().lower(
            {**direct.effects[0], "card": "B-target"},
            context,
        )
        self.assertTrue(direct_plan.intents[0].regeneration_prohibited)
        for handler, effect in (
            (
                DestroyPermanentHandler(),
                {**direct.effects[0], "card": "B-target"},
            ),
            (DestroyPermanentSetHandler(), mass.effects[0]),
        ):
            for mutant in (False, 1, "true"):
                with self.subTest(handler=handler.handler_id, mutant=mutant):
                    with self.assertRaises(SemanticNodeError):
                        handler.lower(
                            {**effect, "regeneration_prohibited": mutant},
                            context,
                        )
        with self.assertRaises(ValueError):
            DestroyPermanentIntent(
                actor="A",
                object_ref="B-target",
                reason="prohibition fixture",
                regeneration_prohibited=1,  # type: ignore[arg-type]
            )


class RegenerationRuntimeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.capabilities = load_default_capability_registry()
        cls.temporary = tempfile.TemporaryDirectory()
        cls.db = focused_card_database(cls.temporary.name)
        cls.mishra, cls.zimone = load_fixture_decks(cls.db)
        cls._prepared_rules_by_players = {}

    @classmethod
    def tearDownClass(cls):
        cls._prepared_rules_by_players.clear()
        cls.db.close()
        cls.temporary.cleanup()

    def session(self, seed: int, *, players: int = 2):
        session = make_session(
            self.db,
            copy.deepcopy(self.mishra),
            copy.deepcopy(self.zimone),
            players=players,
            seed=seed,
            auto_pass_empty=False,
            prepared_rules_by_players=self._prepared_rules_by_players,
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

    def add_card(
        self,
        session,
        *,
        name: str,
        ref: str,
        owner: str = "A",
        zone: str = "battlefield",
    ):
        engine = session.engine
        record = self.db.lookup(name)
        card = CardInstance(
            object_id=f"fixture:{ref}",
            ref=ref,
            oracle_id=record.oracle_id,
            printed_name=record.name,
            owner=owner,
            controller=owner,
            zone=zone,
            zone_timestamp=engine.state.event_sequence + 1,
            acquired_control_turn_count=-1,
            known_to=(list(engine.seats) if zone == "battlefield" else [owner]),
            revealed_to=(list(engine.seats) if zone == "battlefield" else []),
        )
        engine.state.cards[card.object_id] = card
        engine.state.players[owner].zones[zone].append(card.object_id)
        register_generated_programs(
            self.db,
            engine.semantics,
            (record,),
            trust_level="provisional",
            capability_registry=self.capabilities,
            capability_profile=engine.state.config.review_profile,
            promote_exact_runtime_handlers=True,
            promote_exact_effect_programs=True,
        )
        return card

    def add_skeleton(
        self,
        session,
        *,
        ref: str = "A-regenerator",
        owner: str = "A",
    ):
        return self.add_card(
            session,
            name="Drudge Skeletons",
            ref=ref,
            owner=owner,
        )

    @staticmethod
    def prepare_priority(session):
        engine = session.engine
        engine.state.active_player = "A"
        engine.state.started = True
        engine.state.phase = "precombat_main"
        engine.state.step = "main"
        engine.state.stack.clear()
        engine.state.priority_passes = []
        engine.state.pending_decision = None
        engine.state.priority_player = None
        engine.permissions.invalidate_current()
        engine._grant_priority("A")
        engine.pump()

    @staticmethod
    def pass_until_resolved(session):
        for _ in range(24):
            if not session.state.stack:
                return
            principals = session.pending_principals()
            if not principals:
                raise AssertionError("Resolution stopped without a decision")
            result = session.act(principals[0], {"action_id": "pass"})
            if not result.ok:
                raise AssertionError(
                    f"{result.summary}; principal={principals[0]!r}; "
                    f"pending={session.pending_principals()!r}; "
                    f"decision={session.packet(principals[0], full=True).get('decision')!r}"
                )
        raise AssertionError("Regeneration activation did not resolve")

    def assert_replays(self, session):
        expected_hash = authoritative_state_hash(session.state)
        with tempfile.TemporaryDirectory() as temporary:
            record_dir = Path(temporary) / "regeneration-record"
            session.save(record_dir)
            replay = replay_record(record_dir, self.db, verify=True)
        self.assertTrue(replay["ok"], replay)
        self.assertEqual(expected_hash, replay["final_state_hash"])

    def test_activation_creates_public_shield_and_replays(self):
        unpayable = self.session(7011900, players=4)
        unpayable_source = self.add_skeleton(unpayable)
        self.prepare_priority(unpayable)
        unpayable_action = f"activate:{unpayable_source.ref}:ab1"
        unpayable_offers = {
            action["id"]
            for action in unpayable.packet("pilot:A", full=True)["decision"][
                "ctx"
            ]["legal"]["actions"]
        }
        self.assertNotIn(unpayable_action, unpayable_offers)
        before_unpayable = authoritative_state_hash(unpayable.state)
        rejected = unpayable.act(
            "pilot:A",
            {"action_id": unpayable_action},
        )
        self.assertFalse(rejected.ok)
        self.assertEqual(
            before_unpayable,
            authoritative_state_hash(unpayable.state),
        )

        session = self.session(7011901, players=4)
        source = self.add_skeleton(session)
        session.state.players["A"].mana_pool["B"] = 1
        self.prepare_priority(session)
        action_id = f"activate:{source.ref}:ab1"
        offered = {
            action["id"]
            for action in session.packet("pilot:A", full=True)["decision"][
                "ctx"
            ]["legal"]["actions"]
        }
        self.assertIn(action_id, offered)
        session.initial_checkpoint = checkpoint_envelope(session.state)
        session.commands.clear()
        session.decisions.clear()

        result = session.act("pilot:A", {"action_id": action_id})
        self.assertTrue(result.ok, result.summary)
        self.assertEqual(1, len(session.state.stack))
        self.assertEqual(source.object_id, session.state.stack[-1].source_object_id)
        self.pass_until_resolved(session)

        self.assertEqual(1, source.regeneration_shields)
        self.assertEqual(0, session.state.players["A"].mana_pool["B"])
        for principal in ("pilot:A", "pilot:B", "pilot:C", "pilot:D"):
            projected = session.packet(principal, full=True)["state"]
            public = next(
                card
                for card in projected["players"]["A"]["bf"]
                if card["id"] == source.ref
            )
            self.assertEqual(1, public["regen"])
        self.assert_replays(session)

    def test_actual_skithiryx_pays_two_black_to_prevent_its_own_lethal_damage(self):
        session = self.session(7011902, players=4)
        dragon = self.add_card(session, name="Skithiryx, the Blight Dragon", ref="named-regeneration-dragon")
        shocks = tuple(self.add_card(session, name="Shock", ref=f"regeneration-shock-{index}", owner="B", zone="hand")
                       for index in range(2))
        session.state.players["A"].mana_pool["B"] = 2
        session.state.players["B"].mana_pool["R"] = 2
        session.state.config.semantic_policy = "trusted_only"
        self.prepare_priority(session)
        session.initial_checkpoint = checkpoint_envelope(session.state)
        session.commands.clear()
        session.decisions.clear()
        ability, = (ability for ability in session.engine._activated_abilities(dragon)
                    if ability.effect_text.rstrip(".").casefold() == "regenerate skithiryx")
        command = {"action_id": f"activate:{dragon.ref}:{ability.ability_id}", "pay": "auto"}
        before = authoritative_state_hash(session.state)
        rejected = session.act("pilot:B", command)
        self.assertFalse(rejected.ok)
        self.assertEqual(before, authoritative_state_hash(session.state))
        result = session.act("pilot:A", command)
        self.assertTrue(result.ok, result.summary)
        self.pass_until_resolved(session)
        self.assertEqual((1, 0), (dragon.regeneration_shields, session.state.players["A"].mana_pool["B"]))
        for index, shock in enumerate(shocks):
            if session.state.priority_player == "A":
                yielded = session.act("pilot:A", {"action_id": "pass"})
                self.assertTrue(yielded.ok, yielded.summary)
            self.assertEqual("B", session.state.priority_player)
            cast = session.act("pilot:B", {"action_id": "cast:" + shock.ref, "targets": [dragon.ref], "pay": "auto"})
            self.assertTrue(cast.ok, cast.summary)
            self.pass_until_resolved(session)
            current = session.state.cards[dragon.object_id]
            self.assertEqual(("battlefield", 1 - index, 2 if index == 0 else 0, bool(index)),
                             (current.zone, current.regeneration_shields, current.marked_damage, current.tapped))
        self.assert_replays(session)

    def test_targeted_regeneration_creates_shield_on_the_chosen_permanent(self):
        session = self.session(7011910, players=4)
        engine = session.engine
        source = self.add_card(
            session,
            name="Death Ward",
            ref="A-death-ward",
            zone="hand",
        )
        target = self.add_skeleton(
            session,
            ref="C-regeneration-target",
            owner="C",
        )
        engine.state.players["A"].mana_pool["W"] = 1
        self.prepare_priority(session)
        action_id = f"cast:{source.ref}"
        action = next(
            row
            for row in session.packet("pilot:A", full=True)["decision"]["ctx"][
                "legal"
            ]["actions"]
            if row["id"] == action_id
        )
        self.assertIn(target.ref, action["target_schema"]["legal_refs"])
        session.initial_checkpoint = checkpoint_envelope(session.state)
        session.commands.clear()
        session.decisions.clear()

        accepted = session.act(
            "pilot:A",
            {
                "action_id": action_id,
                "targets": [target.ref],
                "pay": "manual",
                "payment": {"W": 1},
            },
        )
        self.assertTrue(accepted.ok, accepted.summary)
        self.pass_until_resolved(session)

        self.assertEqual("graveyard", source.zone)
        self.assertEqual("battlefield", target.zone)
        self.assertEqual(1, target.regeneration_shields)
        for principal in ("pilot:A", "pilot:B", "pilot:C", "pilot:D"):
            projected = session.packet(principal, full=True)["state"]
            public = next(
                card
                for card in projected["players"]["C"]["bf"]
                if card["id"] == target.ref
            )
            self.assertEqual(1, public["regen"])
        self.assert_replays(session)

    def test_attached_regeneration_composes_with_destination_replacement_and_replay(
        self,
    ):
        session = self.session(7011913, players=4)
        engine = session.engine
        engine.state.active_player = "A"
        engine.state.started = True
        engine.state.phase = "precombat_main"
        engine.state.step = "main"
        engine.state.players["A"].mana_pool["B"] = 1
        target = self.add_skeleton(
            session,
            ref="A-strands-target",
            owner="A",
        )
        strands = self.add_card(
            session,
            name="Strands of Undeath",
            ref="A-strands",
            zone="hand",
        )
        engine.move_card(
            strands.object_id,
            "battlefield",
            controller="A",
            aura_target_ref=target.ref,
            reason="Strands interaction witness",
            log=False,
        )
        self.add_card(
            session,
            name="Dauthi Voidwalker",
            ref="A-voidwalker",
            owner="A",
        )
        discarded = [
            engine.state.cards[object_id]
            for object_id in engine.state.players["B"].zones["hand"][:2]
        ]
        template = fixed_affected_player_discard_effect_template(
            "Target player discards two cards."
        )
        self.assertIsNotNone(template)
        assert template is not None
        stack_ref = engine._next_ref("S")
        item = StackItem(
            stack_id=engine._stable_runtime_id("stack", stack_ref),
            ref=stack_ref,
            kind="triggered_ability",
            controller="A",
            label="Strands of Undeath discard witness",
            targets=["B"],
            visibility=list(engine.seats),
        )
        engine.state.stack.append(item)
        engine._begin_resolve_item(
            item,
            template.effects,
            None,
            note="Strands of Undeath discard witness",
        )
        session.initial_checkpoint = checkpoint_envelope(engine.state)
        session.commands.clear()
        session.decisions.clear()

        choice = session.act(
            "pilot:B",
            {
                "action_id": "choose",
                "cards": [card.ref for card in discarded],
            },
        )
        self.assertTrue(choice.ok, choice.summary)
        while (
            engine.state.pending_decision is not None
            and engine.state.pending_decision.kind == "replacement.order"
        ):
            principal = session.pending_principals()[0]
            projected = StateProjector(self.db, engine.state)._decision(
                principal
            )
            self.assertIsNotNone(projected)
            assert projected is not None
            selected = projected["ctx"]["options"][0]["id"]
            replacement = session.act(
                principal,
                {
                    "action_id": "choose",
                    "replacement": selected,
                    "plan": "ORDER_REPLACEMENTS",
                    "reason": "Choose the discard destination replacement.",
                },
            )
            self.assertTrue(replacement.ok, replacement.summary)

        self.assertTrue(all(card.zone == "exile" for card in discarded))
        self.assertTrue(all(card.counters["void"] == 1 for card in discarded))
        self.assertEqual(target.object_id, strands.attached_to)
        offered = [
            action
            for action in session.packet("pilot:A", full=True)["decision"][
                "ctx"
            ]["legal"]["actions"]
            if action["id"].startswith(f"activate:{strands.ref}:")
        ]
        self.assertEqual(1, len(offered))
        action_id = offered[0]["id"]
        activated = session.act("pilot:A", {"action_id": action_id})
        self.assertTrue(activated.ok, activated.summary)
        self.pass_until_resolved(session)

        self.assertEqual(1, target.regeneration_shields)
        self.assertEqual(0, engine.state.players["A"].mana_pool["B"])
        self.assertEqual(target.object_id, strands.attached_to)
        self.assert_replays(session)

    def test_regeneration_prohibition_preserves_other_destruction_protections(self):
        session = self.session(7011911, players=4)
        engine = session.engine
        shielded = self.add_skeleton(
            session,
            ref="B-shielded-regenerator",
            owner="B",
        )
        indestructible = self.add_skeleton(
            session,
            ref="C-indestructible-regenerator",
            owner="C",
        )
        ordinary = self.add_skeleton(
            session,
            ref="D-ordinary-regenerator",
            owner="D",
        )
        for card in (shielded, indestructible, ordinary):
            create_regeneration_shield(
                engine,
                card.ref,
                actor=card.controller,
                reason="prohibition interaction witness",
                logical_object_id=card.logical_object_id,
            )
        shielded.counters["shield"] = 1
        indestructible.temporary_keywords.append("indestructible")

        result = destroy_permanent_refs(
            engine,
            (shielded.ref, indestructible.ref, ordinary.ref),
            actor="A",
            reason="Terminate and Wrath of God witness",
            regeneration_prohibited=True,
        )

        self.assertEqual((ordinary.object_id,), result.destroyed_object_ids)
        self.assertEqual((shielded.object_id,), result.shielded_object_ids)
        self.assertEqual(
            (indestructible.object_id,),
            result.indestructible_object_ids,
        )
        self.assertEqual((), result.regenerated_object_ids)
        self.assertEqual(1, shielded.regeneration_shields)
        self.assertNotIn("shield", shielded.counters)
        self.assertEqual(1, indestructible.regeneration_shields)
        self.assertEqual("graveyard", ordinary.zone)

    def test_regeneration_prohibited_mass_destruction_is_atomic_and_replays(self):
        session = self.session(7011912, players=4)
        engine = session.engine
        wrath = self.add_card(
            session,
            name="Wrath of God",
            ref="A-wrath-of-god",
            zone="hand",
        )
        shielded = self.add_skeleton(
            session,
            ref="A-shielded-creature",
            owner="A",
        )
        ordinary = self.add_skeleton(
            session,
            ref="B-ordinary-creature",
            owner="B",
        )
        regenerated = self.add_skeleton(
            session,
            ref="C-regenerated-creature",
            owner="C",
        )
        indestructible = self.add_skeleton(
            session,
            ref="D-indestructible-creature",
            owner="D",
        )
        for card in (shielded, regenerated, indestructible):
            create_regeneration_shield(
                engine,
                card.ref,
                actor=card.controller,
                reason="Wrath of God witness",
                logical_object_id=card.logical_object_id,
            )
        shielded.counters["shield"] = 1
        indestructible.temporary_keywords.append("indestructible")
        engine.state.players["A"].mana_pool.update({"C": 2, "W": 2})
        self.prepare_priority(session)
        action_id = f"cast:{wrath.ref}"
        session.initial_checkpoint = checkpoint_envelope(session.state)
        session.commands.clear()
        session.decisions.clear()

        accepted = session.act(
            "pilot:A",
            {
                "action_id": action_id,
                "pay": "manual",
                "payment": {"C": 2, "W": 2},
            },
        )
        self.assertTrue(accepted.ok, accepted.summary)
        self.pass_until_resolved(session)

        self.assertEqual("graveyard", wrath.zone)
        self.assertEqual("battlefield", shielded.zone)
        self.assertEqual(1, shielded.regeneration_shields)
        self.assertNotIn("shield", shielded.counters)
        self.assertEqual("graveyard", ordinary.zone)
        self.assertEqual("graveyard", regenerated.zone)
        self.assertEqual("battlefield", indestructible.zone)
        self.assertEqual(1, indestructible.regeneration_shields)
        for principal in ("pilot:A", "pilot:B", "pilot:C", "pilot:D"):
            projected = session.packet(principal, full=True)["state"]["players"]
            self.assertIn(
                shielded.ref,
                {card["id"] for card in projected["A"]["bf"]},
            )
            self.assertIn(
                regenerated.ref,
                {card["id"] for card in projected["C"]["gy"]},
            )
        self.assert_replays(session)

    def test_regeneration_replaces_effect_and_state_based_destruction(self):
        session = self.session(7011902, players=3)
        engine = session.engine
        source = self.add_skeleton(session)
        create_regeneration_shield(
            engine,
            source.ref,
            actor="A",
            reason="effect witness",
            logical_object_id=source.logical_object_id,
        )
        create_regeneration_shield(
            engine,
            source.ref,
            actor="A",
            reason="second effect witness",
            logical_object_id=source.logical_object_id,
        )
        engine.change_control(
            source.object_id,
            "C",
            reason="regeneration control-change witness",
        )

        effect = destroy_permanent_refs(
            engine,
            (source.ref,),
            actor="B",
            reason="effect destruction witness",
        )
        self.assertEqual((source.object_id,), effect.regenerated_object_ids)
        self.assertEqual("battlefield", source.zone)
        self.assertEqual("C", source.controller)
        self.assertEqual(1, source.regeneration_shields)

        source.marked_damage = 1
        source.deathtouch_damage = True
        plan = prepare_destructions(
            engine,
            (request_for_card(source),),
            cause=DestructionCause.STATE_BASED_ACTION,
            actor=None,
            reason="lethal damage state-based action",
        )
        self.assertEqual(
            DestructionDisposition.REGENERATION,
            plan.entries[0].disposition,
        )
        state_based = commit_destruction_plan(engine, plan)
        self.assertEqual(
            (source.object_id,), state_based.regenerated_object_ids
        )
        self.assertEqual("battlefield", source.zone)
        self.assertEqual(0, source.marked_damage)
        self.assertFalse(source.deathtouch_damage)

    def test_regeneration_taps_clears_damage_and_removes_from_combat(self):
        session = self.session(7011903, players=4)
        engine = session.engine
        source = self.add_skeleton(session)
        source.marked_damage = 8
        source.deathtouch_damage = True
        source.attacking = "C"
        engine.state.combat.attackers[source.object_id] = "C"
        engine.state.combat.attack_target_context[source.object_id] = {
            "defender": "C",
            "target_kind": "player",
        }
        create_regeneration_shield(
            engine,
            source.ref,
            actor="A",
            reason="combat witness",
            logical_object_id=source.logical_object_id,
        )

        with (
            patch(
                "quorune.regeneration.tap_state.set_permanent_tapped",
                wraps=tap_state.set_permanent_tapped,
            ) as tap_owner,
            patch(
                "quorune.regeneration.damage_results.clear_permanent_damage",
                wraps=damage_results.clear_permanent_damage,
            ) as damage_owner,
            patch.object(
                engine,
                "_remove_object_from_combat",
                wraps=engine._remove_object_from_combat,
            ) as combat_owner,
        ):
            result = destroy_permanent_refs(
                engine,
                (source.ref,),
                actor="D",
                reason="combat destruction witness",
            )

        tap_owner.assert_called_once()
        damage_owner.assert_called_once()
        combat_owner.assert_called_once()

        self.assertEqual((source.object_id,), result.regenerated_object_ids)
        self.assertTrue(source.tapped)
        self.assertEqual(0, source.marked_damage)
        self.assertFalse(source.deathtouch_damage)
        self.assertIsNone(source.attacking)
        self.assertNotIn(source.object_id, engine.state.combat.attackers)
        self.assertIn(
            "combat.remove", [event.code for event in engine.state.events]
        )

    def test_single_shield_removes_only_the_regenerating_blocker(self):
        session = self.session(7011926, players=4)
        engine = session.engine
        attacker = self.add_skeleton(session, ref="D-attacker", owner="D")
        blocker = self.add_skeleton(session)
        other = self.add_skeleton(session, ref="A-other")
        combat = engine.state.combat
        attacker.attacking = "A"
        combat.attackers[attacker.object_id] = "A"
        combat.attack_target_context[attacker.object_id] = {
            "defender": "A", "target_kind": "player",
        }
        combat.blockers[attacker.object_id] = [blocker.object_id, other.object_id]
        blocker.blocking = other.blocking = attacker.object_id
        blocker.marked_damage = 3
        blocker.deathtouch_damage = True
        create_regeneration_shield(
            engine, blocker.ref, actor="A", reason="blocker shield",
            logical_object_id=blocker.logical_object_id,
        )
        first = destroy_permanent_refs(
            engine, (blocker.ref,), actor="C", reason="first destruction",
        )
        self.assertEqual((blocker.object_id,), first.regenerated_object_ids)
        self.assertEqual(
            ("battlefield", True, 0, False, None, 0),
            (blocker.zone, blocker.tapped, blocker.marked_damage,
             blocker.deathtouch_damage, blocker.blocking, blocker.regeneration_shields),
        )
        self.assertEqual([other.object_id], combat.blockers[attacker.object_id])
        self.assertEqual(attacker.object_id, other.blocking)
        self.assertEqual("A", attacker.attacking)
        second = destroy_permanent_refs(
            engine, (blocker.ref,), actor="C", reason="second destruction",
        )
        self.assertEqual((), second.regenerated_object_ids)
        self.assertEqual("graveyard", blocker.zone)

    @staticmethod
    def regeneration_source(engine, target, source, *, prohibit=False):
        # Supply the evaluated relationship only, leaving replacement selection,
        # identity checks, lifetime, and mutation to the actual engine.
        from quorune.continuous_effect_model import ContinuousObjectIdentity
        from quorune.regeneration import RegenerationSource

        grant = RegenerationSource(
            ContinuousObjectIdentity(source.object_id, source.logical_object_id),
            ContinuousObjectIdentity(target.object_id, target.logical_object_id),
            prohibits=prohibit,
        )
        effective = engine._effective_card_data

        def with_grant(card, **options):
            data = effective(card, **options)
            if getattr(card, "object_id", None) == target.object_id:
                return {**data, "regeneration_sources": (grant,)}
            return data

        return patch.object(engine, "_effective_card_data", side_effect=with_grant)

    def test_static_regeneration_survives_effect_and_lethal_then_ends(self):
        session = self.session(7011927, players=4)
        engine = session.engine
        source = self.add_skeleton(session, owner="C", ref="C-provider")
        target = self.add_skeleton(session)
        with self.regeneration_source(engine, target, source):
            for cause in (DestructionCause.EFFECT, DestructionCause.STATE_BASED_ACTION):
                target.marked_damage = 2
                target.deathtouch_damage = True
                plan = prepare_destructions(
                    engine, (request_for_card(target),), cause=cause,
                    actor=None if cause is DestructionCause.STATE_BASED_ACTION else "B",
                    reason="repeat regeneration",
                )
                result = commit_destruction_plan(engine, plan)
                self.assertEqual((target.object_id,), result.regenerated_object_ids)
                self.assertEqual(
                    ("battlefield", True, 0, False, 0),
                    (target.zone, target.tapped, target.marked_damage,
                     target.deathtouch_damage, target.regeneration_shields),
                )
            stale = prepare_destructions(
                engine, (request_for_card(target),), cause=DestructionCause.EFFECT,
                actor="D", reason="provider removal",
            )
            engine.move_card(source.object_id, "graveyard", reason="provider leaves")
            before = authoritative_state_hash(engine.state)
            with self.assertRaisesRegex(DestructionError, "stale"):
                commit_destruction_plan(engine, stale)
            self.assertEqual(before, authoritative_state_hash(engine.state))
            after = destroy_permanent_refs(
                engine, (target.ref,), actor="D", reason="provider gone",
            )
            self.assertEqual((target.object_id,), after.destroyed_object_ids)
            self.assertEqual("graveyard", target.zone)

    def test_prior_prohibition_allows_announcement_and_resolution_only(self):
        for casting in (False, True):
            with self.subTest(casting=casting):
                session = self.session(7011928, players=4)
                engine = session.engine
                target = self.add_skeleton(session)
                source = self.add_skeleton(session, owner="D", ref="D-prohibition")
                if casting:
                    ward = self.add_card(session, name="Death Ward", ref="A-ward", zone="hand")
                    command = {
                        "action_id": f"cast:{ward.ref}", "targets": [target.ref],
                        "pay": "manual", "payment": {"W": 1},
                    }
                    session.state.players["A"].mana_pool["W"] = 1
                else:
                    command = {"action_id": f"activate:{target.ref}:ab1"}
                    session.state.players["A"].mana_pool["B"] = 1
                with self.regeneration_source(engine, target, source, prohibit=True):
                    self.prepare_priority(session)
                    session.initial_checkpoint = checkpoint_envelope(session.state)
                    session.commands.clear()
                    session.decisions.clear()
                    accepted = session.act("pilot:A", command)
                    self.assertTrue(accepted.ok, accepted.summary)
                    self.assertEqual(1, len(engine.state.stack))
                    self.pass_until_resolved(session)
                    self.assertEqual(1, target.regeneration_shields)
                    self.assertFalse(target.tapped)
                    for seat in "ABCD":
                        view = session.packet(f"pilot:{seat}", full=True)["state"]
                        public = next(card for card in view["players"]["A"]["bf"]
                                      if card["id"] == target.ref)
                        self.assertEqual(1, public["regen"])
                        self.assertNotIn(source.logical_object_id, json.dumps(public))
                    self.assert_replays(session)
                    result = destroy_permanent_refs(
                        engine, (target.ref,), actor="C", reason="prohibited",
                    )
                    self.assertEqual((), result.regenerated_object_ids)
                    self.assertEqual((target.object_id,), result.destroyed_object_ids)
                    self.assertEqual("graveyard", target.zone)

    def test_static_and_finite_regeneration_are_separate_choices(self):
        from quorune.replacement.ordering import ReplacementChoiceRequired

        for use_static in (True, False):
            with self.subTest(use_static=use_static):
                session = self.session(7011929, players=4)
                engine = session.engine
                source = self.add_skeleton(session, owner="D", ref="D-provider")
                target = self.add_skeleton(session, owner="B", ref="B-target")
                create_regeneration_shield(
                    engine, target.ref, actor="A", reason="choice witness",
                    logical_object_id=target.logical_object_id,
                )
                target.marked_damage = 1
                with self.regeneration_source(engine, target, source):
                    def plan(selections=()):
                        return prepare_destructions(
                            engine, (request_for_card(target),),
                            cause=DestructionCause.EFFECT, actor="C",
                            reason="competing regeneration",
                            replacement_selections=selections,
                        )

                    before = authoritative_state_hash(engine.state)
                    with self.assertRaises(ReplacementChoiceRequired) as raised:
                        plan()
                    self.assertEqual("B", raised.exception.pending.choice.chooser)
                    self.assertEqual(2, len(raised.exception.pending.choice.options))
                    self.assertEqual(before, authoritative_state_hash(engine.state))
                    chosen = next(effect.effect_id for effect in raised.exception.effects
                                  if (":static_regeneration:" in effect.effect_id) == use_static)
                    selected = plan((chosen,))
                    self.assertEqual(selected, plan((chosen,)))
                    self.assertEqual(before, authoritative_state_hash(engine.state))
                    result = commit_destruction_plan(engine, selected)
                    self.assertEqual((target.object_id,), result.regenerated_object_ids)
                    self.assertEqual(int(use_static), target.regeneration_shields)
                    self.assertTrue(target.tapped)
                    self.assertEqual(0, target.marked_damage)

    def add_regeneration_aura(self, session, target, *, prohibit=False, ref="C-grant"):
        from quorune.continuous_effect_model import ContinuousOperation, Layer
        from quorune.continuous_effect_state import (
            ResolutionEffectSource, create_resolution_continuous_effect,
        )
        from quorune.regeneration import AURA_PROHIBITS_REGENERATION, AURA_REGENERATES

        engine = session.engine
        aura = self.add_card(
            session, name="Strands of Undeath", owner="C", ref=ref, zone="hand",
        )
        engine.move_card(
            aura.object_id, "battlefield", controller="C", aura_target_ref=target.ref,
            reason="attach prior to the continuous grant", log=False,
        )
        self.assertEqual(target.object_id, aura.attached_to)
        ability = AURA_PROHIBITS_REGENERATION if prohibit else AURA_REGENERATES
        grant = create_resolution_continuous_effect(
            engine, source=ResolutionEffectSource("S-grant", aura.object_id, aura.logical_object_id),
            targets=(aura,), layer=Layer.ABILITY, sublayer="6",
            operations=(ContinuousOperation("add_ability", ability),),
        )
        self.assertIsNotNone(grant)
        return aura

    def test_attached_grant_replaces_twice_and_ends_on_departure(self):
        session = self.session(7011943, players=4)
        engine = session.engine
        target = self.add_skeleton(session)
        aura = self.add_regeneration_aura(session, target)
        for cause in (DestructionCause.EFFECT, DestructionCause.STATE_BASED_ACTION):
            target.marked_damage = 2
            target.deathtouch_damage = True
            target.tapped = False
            plan = prepare_destructions(
                engine, (request_for_card(target),), cause=cause,
                actor="D" if cause is DestructionCause.EFFECT else None,
                reason="attached regeneration",
            )
            self.assertEqual(aura.object_id, plan.entries[0].static_source.source.object_id)
            result = commit_destruction_plan(engine, plan)
            self.assertEqual((target.object_id,), result.regenerated_object_ids)
            self.assertEqual(("battlefield", True, 0, False, 0), (
                target.zone, target.tapped, target.marked_damage,
                target.deathtouch_damage, target.regeneration_shields,
            ))
        engine.move_card(aura.object_id, "graveyard", reason="provider gone")
        result = destroy_permanent_refs(engine, (target.ref,), actor="D", reason="third")
        self.assertEqual((target.object_id,), result.destroyed_object_ids)

    def test_attached_ban_preserves_counter_and_suppresses_both_grants(self):
        session = self.session(7011944, players=4)
        engine = session.engine
        target = self.add_skeleton(session)
        self.add_regeneration_aura(session, target)
        self.add_regeneration_aura(session, target, prohibit=True, ref="C-ban")
        target.counters["shield"] = 1
        create_regeneration_shield(
            engine, target.ref, actor="A", reason="shield while banned",
            logical_object_id=target.logical_object_id,
        )
        result = destroy_permanent_refs(engine, (target.ref,), actor="D", reason="first")
        self.assertEqual((target.object_id,), result.shielded_object_ids)
        self.assertEqual((False, 1, 0), (
            target.tapped, target.regeneration_shields, target.counters.get("shield", 0),
        ))
        result = destroy_permanent_refs(engine, (target.ref,), actor="D", reason="second")
        self.assertEqual((target.object_id,), result.destroyed_object_ids)

    def test_changed_aura_invalidates_even_the_pending_finite_choice(self):
        from quorune.replacement.ordering import ReplacementChoiceRequired

        session = self.session(7011945, players=4)
        engine = session.engine
        target = self.add_skeleton(session, owner="B", ref="B-target")
        first = self.add_regeneration_aura(session, target)
        create_regeneration_shield(
            engine, target.ref, actor="B", reason="finite alternative",
            logical_object_id=target.logical_object_id,
        )

        def prepare(selections=()):
            return prepare_destructions(
                engine, (request_for_card(target),), cause=DestructionCause.EFFECT,
                actor="D", reason="pending finite choice", replacement_selections=selections,
            )

        def finite_option():
            with self.assertRaises(ReplacementChoiceRequired) as pending:
                prepare()
            choice = pending.exception.pending.choice
            self.assertEqual("B", choice.chooser)
            return next(item for item in choice.options if item.endswith(":regeneration"))

        old = finite_option()
        self.assertEqual(old, finite_option())
        engine.move_card(first.object_id, "graveyard", reason="old grant ends")
        self.add_regeneration_aura(session, target, ref="C-new-grant")
        before = authoritative_state_hash(engine.state)
        current = finite_option()
        self.assertNotEqual(old, current)
        with self.assertRaises(DestructionError):
            prepare((old,))
        self.assertEqual(before, authoritative_state_hash(engine.state))
        result = commit_destruction_plan(engine, prepare((current,)))
        self.assertEqual((target.object_id,), result.regenerated_object_ids)
        self.assertEqual(0, target.regeneration_shields)

    def test_attached_ban_permits_cast_and_activation_with_replay(self):
        for casting in (False, True):
            with self.subTest(casting=casting):
                session = self.session(7011946, players=4)
                engine = session.engine
                target = self.add_skeleton(session)
                source = self.add_regeneration_aura(session, target, prohibit=True)
                if casting:
                    spell = self.add_card(session, name="Death Ward", ref="A-ward", zone="hand")
                    session.state.players["A"].mana_pool["W"] = 1
                    command = {
                        "action_id": f"cast:{spell.ref}", "targets": [target.ref],
                        "pay": "manual", "payment": {"W": 1},
                    }
                else:
                    session.state.players["A"].mana_pool["B"] = 1
                    command = {"action_id": f"activate:{target.ref}:ab1"}
                self.prepare_priority(session)
                session.initial_checkpoint = checkpoint_envelope(session.state)
                session.commands.clear()
                session.decisions.clear()
                result = session.act("pilot:A", command)
                self.assertTrue(result.ok, result.summary)
                self.pass_until_resolved(session)
                self.assertEqual(1, target.regeneration_shields)
                for seat in "ABCD":
                    view = session.packet(f"pilot:{seat}", full=True)["state"]
                    public = next(row for row in view["players"]["A"]["bf"]
                                  if row["id"] == target.ref)
                    self.assertEqual(1, public["regen"])
                    self.assertNotIn(source.logical_object_id, json.dumps(public))
                self.assert_replays(session)
                result = destroy_permanent_refs(
                    engine, (target.ref,), actor="D", reason="continuous prohibition",
                )
                self.assertEqual((target.object_id,), result.destroyed_object_ids)

    def test_lost_regeneration_ban_invalidates_commit_without_suspending(self):
        from quorune.replacement.ordering import ReplacementChoiceRequired

        session = self.session(7011941, players=4)
        engine = session.engine
        source = self.add_skeleton(session, owner="D", ref="D-ban")
        target = self.add_skeleton(session, owner="B", ref="B-warded")
        other = self.add_skeleton(session)
        target.counters["shield"] = 1
        target.marked_damage = 1
        create_regeneration_shield(
            engine, target.ref, actor="B", reason="shield before ban",
            logical_object_id=target.logical_object_id,
        )

        def prepare():
            return prepare_destructions(
                engine, tuple(request_for_card(card) for card in (target, other)),
                cause=DestructionCause.EFFECT, actor="C", reason="ban expires",
            )

        with self.regeneration_source(engine, target, source, prohibit=True):
            stale = prepare()
            engine.move_card(source.object_id, "graveyard", reason="ban expires")
            before = authoritative_state_hash(engine.state)
            with self.assertRaisesRegex(DestructionError, "stale") as caught:
                commit_destruction_plan(engine, stale)
            self.assertIsInstance(caught.exception.__cause__, ReplacementChoiceRequired)
            self.assertEqual(before, authoritative_state_hash(engine.state))
            self.assertEqual(("battlefield", "battlefield"), (target.zone, other.zone))
            self.assertEqual((1, 1, 1), (
                target.regeneration_shields, target.counters["shield"], target.marked_damage,
            ))
            with self.assertRaises(ReplacementChoiceRequired) as fresh:
                prepare()
            self.assertEqual("B", fresh.exception.pending.choice.chooser)
            self.assertEqual(2, len(fresh.exception.pending.choice.options))
            self.assertEqual(before, authoritative_state_hash(engine.state))

    def test_departed_static_choice_cannot_become_a_destination_selection(self):
        from quorune.replacement.ordering import ReplacementChoiceRequired

        session = self.session(7011942, players=4)
        engine = session.engine
        source = self.add_skeleton(session, owner="C", ref="C-grant")
        target = self.add_skeleton(session, owner="D", ref="D-warded")
        create_regeneration_shield(
            engine, target.ref, actor="D", reason="alternative",
            logical_object_id=target.logical_object_id,
        )

        def prepare(selections=()):
            return prepare_destructions(
                engine, (request_for_card(target),), cause=DestructionCause.EFFECT,
                actor="B", reason="departed grant", replacement_selections=selections,
            )

        with self.regeneration_source(engine, target, source):
            with self.assertRaises(ReplacementChoiceRequired) as pending:
                prepare()
            chosen = next(option for option in pending.exception.pending.choice.options
                          if ":static_regeneration:" in option)
            selected = prepare((chosen,))
            engine.move_card(source.object_id, "graveyard", reason="grant expires")
            before = authoritative_state_hash(engine.state)
            for selection in (chosen, {"effect_id": chosen}):
                with self.subTest(selection=selection):
                    with self.assertRaisesRegex(DestructionError, "stale"):
                        prepare((selection,))
                    self.assertEqual(before, authoritative_state_hash(engine.state))
            with self.assertRaisesRegex(DestructionError, "stale"):
                commit_destruction_plan(engine, selected)
            self.assertEqual(before, authoritative_state_hash(engine.state))
            fresh = prepare()
            self.assertEqual(fresh, prepare())
            result = commit_destruction_plan(engine, fresh)
            self.assertEqual((target.object_id,), result.regenerated_object_ids)
            self.assertEqual((0, True), (target.regeneration_shields, target.tapped))

    def test_static_regeneration_uses_pre_move_snapshot_for_source_and_recipient(self):
        session = self.session(7011930, players=4)
        engine = session.engine
        source = self.add_skeleton(session, owner="B", ref="B-provider")
        target = self.add_skeleton(session)
        with self.regeneration_source(engine, target, source):
            result = destroy_permanent_refs(
                engine, (source.ref, target.ref), actor="D", reason="same destruction batch",
            )
            self.assertEqual((source.object_id,), result.destroyed_object_ids)
            self.assertEqual((target.object_id,), result.regenerated_object_ids)
            self.assertEqual("graveyard", source.zone)
            self.assertTrue(target.tapped)
            engine.move_card(source.object_id, "battlefield", reason="new incarnation")
            retry = destroy_permanent_refs(
                engine, (target.ref,), actor="D", reason="old provider remains gone",
            )
            self.assertEqual((target.object_id,), retry.destroyed_object_ids)

    def test_continuous_prohibition_preserves_counter_then_blocks_lethal_regeneration(self):
        session = self.session(7011931, players=4)
        engine = session.engine
        source = self.add_skeleton(session, owner="C", ref="C-prohibition")
        target = self.add_skeleton(session)
        target.counters["shield"] = 1
        with self.regeneration_source(engine, target, source, prohibit=True):
            create_regeneration_shield(
                engine, target.ref, actor="A", reason="pending prohibition",
                logical_object_id=target.logical_object_id,
            )
            effect = destroy_permanent_refs(
                engine, (target.ref,), actor="D", reason="counter still available",
            )
            self.assertEqual((target.object_id,), effect.shielded_object_ids)
            self.assertEqual(0, target.counters.get("shield", 0))
            self.assertEqual(1, target.regeneration_shields)
            self.assertFalse(target.tapped)
            target.marked_damage = 3
            lethal = prepare_destructions(
                engine, (request_for_card(target),), cause=DestructionCause.STATE_BASED_ACTION,
                actor=None, reason="prohibited lethal regeneration",
            )
            result = commit_destruction_plan(engine, lethal)
            self.assertEqual((target.object_id,), result.destroyed_object_ids)
            self.assertEqual((), result.regenerated_object_ids)
            self.assertEqual("graveyard", target.zone)

    def test_new_static_provider_invalidates_ordinary_batch_before_mutation(self):
        session = self.session(7011932, players=4)
        engine = session.engine
        source = self.add_skeleton(session, owner="B", ref="B-provider")
        target = self.add_skeleton(session)
        other = self.add_skeleton(session, owner="C", ref="C-other")
        stale = prepare_destructions(
            engine, tuple(request_for_card(card) for card in (target, other)),
            cause=DestructionCause.EFFECT, actor="D", reason="changed before commit",
        )
        before = authoritative_state_hash(engine.state)
        with self.regeneration_source(engine, target, source):
            with self.assertRaisesRegex(DestructionError, "stale"):
                commit_destruction_plan(engine, stale)
        self.assertEqual(before, authoritative_state_hash(engine.state))
        self.assertEqual(("battlefield", "battlefield"), (target.zone, other.zone))

    def test_invalid_regeneration_source_aborts_the_whole_batch(self):
        session = self.session(7011933, players=4)
        engine = session.engine
        target = self.add_skeleton(session, owner="C", ref="C-target")
        other = self.add_skeleton(session)
        other.counters["shield"] = 1
        effective = engine._effective_card_data

        def malformed(card, **options):
            data = effective(card, **options)
            if getattr(card, "object_id", None) == target.object_id:
                return {**data, "regeneration_sources": ({"prohibits": True},)}
            return data

        before = authoritative_state_hash(engine.state)
        with patch.object(engine, "_effective_card_data", side_effect=malformed):
            with self.assertRaisesRegex(DestructionError, "typed effective sources"):
                destroy_permanent_refs(
                    engine, (other.ref, target.ref), actor="B", reason="invalid source",
                )
        self.assertEqual(before, authoritative_state_hash(engine.state))
        self.assertEqual(1, other.counters["shield"])
        self.assertEqual(("battlefield", "battlefield"), (other.zone, target.zone))

    def test_bad_regeneration_damage_aborts_before_companion_destruction(self):
        session = self.session(7011934, players=4)
        engine = session.engine
        target = self.add_skeleton(session)
        other = self.add_skeleton(session, owner="B", ref="B-other")
        create_regeneration_shield(
            engine, target.ref, actor="A", reason="preflight",
            logical_object_id=target.logical_object_id,
        )
        plan = prepare_destructions(
            engine, tuple(request_for_card(card) for card in (other, target)),
            cause=DestructionCause.EFFECT, actor="D", reason="bad damage snapshot",
        )
        target.marked_damage = -1
        before = authoritative_state_hash(engine.state)
        with self.assertRaisesRegex(DestructionError, "damage state"):
            commit_destruction_plan(engine, plan)
        self.assertEqual(before, authoritative_state_hash(engine.state))
        self.assertEqual("battlefield", other.zone)
        self.assertEqual(1, target.regeneration_shields)
        target.marked_damage = 1
        result = commit_destruction_plan(engine, plan)
        self.assertEqual((other.object_id,), result.destroyed_object_ids)
        self.assertEqual((target.object_id,), result.regenerated_object_ids)
        self.assertEqual(0, target.marked_damage)

    def test_prohibition_phasing_out_restores_the_unconsumed_shield(self):
        session = self.session(7011935, players=4)
        engine = session.engine
        target = self.add_skeleton(session)
        source = self.add_skeleton(session, owner="B", ref="B-restriction")
        with self.regeneration_source(engine, target, source, prohibit=True):
            create_regeneration_shield(
                engine, target.ref, actor="A", reason="currently prohibited",
                logical_object_id=target.logical_object_id,
            )
            stale = prepare_destructions(
                engine, (request_for_card(target),), cause=DestructionCause.EFFECT,
                actor="C", reason="prohibited",
            )
            self.assertEqual((target.object_id,), stale.destroyed_object_ids)
            source.phased_out = True
            before = authoritative_state_hash(engine.state)
            with self.assertRaisesRegex(DestructionError, "stale"):
                commit_destruction_plan(engine, stale)
            self.assertEqual(before, authoritative_state_hash(engine.state))
            with patch(
                "quorune.regeneration.tap_state.set_permanent_tapped",
                wraps=tap_state.set_permanent_tapped,
            ) as tap_owner:
                result = destroy_permanent_refs(
                    engine, (target.ref,), actor="C", reason="prohibition phased out",
                )
            self.assertEqual((target.object_id,), result.regenerated_object_ids)
            self.assertEqual("A", tap_owner.call_args.kwargs["actor"])
            self.assertEqual(0, target.regeneration_shields)
            self.assertTrue(target.tapped)

    def test_regeneration_shields_expire_at_cleanup_and_zone_change(self):
        session = self.session(7011904)
        engine = session.engine
        source = self.add_skeleton(session)
        for _ in range(2):
            create_regeneration_shield(
                engine,
                source.ref,
                actor="A",
                reason="cleanup witness",
                logical_object_id=source.logical_object_id,
            )
        self.assertEqual(2, source.regeneration_shields)

        engine._finish_cleanup()
        self.assertEqual(0, source.regeneration_shields)

        create_regeneration_shield(
            engine,
            source.ref,
            actor="A",
            reason="zone-change witness",
            logical_object_id=source.logical_object_id,
        )
        engine.move_card(source.object_id, "graveyard", log=False)
        self.assertEqual(0, source.regeneration_shields)
        self.assertNotIn("regeneration_shields", source.to_dict())
        prior_incarnation = source.logical_object_id
        engine.move_card(source.object_id, "battlefield", log=False)
        self.assertNotEqual(prior_incarnation, source.logical_object_id)
        create_regeneration_shield(
            engine,
            source.ref,
            actor="A",
            reason="stale incarnation witness",
            logical_object_id=prior_incarnation,
        )
        self.assertEqual(0, source.regeneration_shields)

    def test_regeneration_does_not_replace_sacrifice_exile_or_zero_toughness(self):
        sacrifice = self.session(7011907)
        sacrificed = self.add_skeleton(sacrifice, ref="A-sacrifice")
        create_regeneration_shield(
            sacrifice.engine,
            sacrificed.ref,
            actor="A",
            reason="sacrifice distinction",
            logical_object_id=sacrificed.logical_object_id,
        )
        sacrifice.engine.apply_effect(
            {"op": "sacrifice", "card": sacrificed.ref},
            actor="A",
        )
        self.assertEqual("graveyard", sacrificed.zone)
        self.assertEqual(0, sacrificed.regeneration_shields)

        exile = self.session(7011908)
        exiled = self.add_skeleton(exile, ref="A-exile")
        create_regeneration_shield(
            exile.engine,
            exiled.ref,
            actor="A",
            reason="exile distinction",
            logical_object_id=exiled.logical_object_id,
        )
        exile_permanent(
            exile.engine,
            exiled.ref,
            actor="B",
            reason="exile distinction",
        )
        self.assertEqual("exile", exiled.zone)
        self.assertEqual(0, exiled.regeneration_shields)

        zero = self.session(7011909)
        zero_toughness = self.add_skeleton(zero, ref="A-zero")
        create_regeneration_shield(
            zero.engine,
            zero_toughness.ref,
            actor="A",
            reason="zero-toughness distinction",
            logical_object_id=zero_toughness.logical_object_id,
        )
        zero_toughness.annotations["copy_overrides"] = {
            "name": zero_toughness.printed_name,
            "type_line": "Creature — Skeleton",
            "power": "1",
            "toughness": "0",
        }
        zero.engine._stabilize()
        self.assertEqual("graveyard", zero_toughness.zone)
        self.assertEqual(0, zero_toughness.regeneration_shields)

    def test_stale_and_competing_replacements_fail_before_mutation(self):
        session = self.session(7011905)
        engine = session.engine
        source = self.add_skeleton(session)
        create_regeneration_shield(
            engine,
            source.ref,
            actor="A",
            reason="stale witness",
            logical_object_id=source.logical_object_id,
        )
        plan = prepare_destructions(
            engine,
            (request_for_card(source),),
            cause=DestructionCause.EFFECT,
            actor="B",
            reason="stale destruction witness",
        )
        source.regeneration_shields += 1
        before_stale = authoritative_state_hash(engine.state)
        with self.assertRaisesRegex(DestructionError, "stale"):
            commit_destruction_plan(engine, plan)
        self.assertEqual(before_stale, authoritative_state_hash(engine.state))

        source.regeneration_shields = 1
        source.counters["shield"] = 1
        before_choice = authoritative_state_hash(engine.state)
        from quorune.replacement.ordering import ReplacementChoiceRequired
        with self.assertRaises(ReplacementChoiceRequired) as required:
            prepare_destructions(
                engine,
                (request_for_card(source),),
                cause=DestructionCause.EFFECT,
                actor="B",
                reason="competing replacement witness",
            )
        self.assertEqual(source.controller, required.exception.pending.choice.chooser)
        self.assertEqual(2, len(required.exception.pending.choice.options))
        self.assertEqual(before_choice, authoritative_state_hash(engine.state))

        source.temporary_keywords.append("indestructible")
        protected = prepare_destructions(
            engine,
            (request_for_card(source),),
            cause=DestructionCause.EFFECT,
            actor="B",
            reason="Indestructible witness",
        )
        self.assertEqual(
            DestructionDisposition.INDESTRUCTIBLE,
            protected.entries[0].disposition,
        )

    def test_regeneration_disposition_mutant_is_killed(self):
        session = self.session(7011906)
        engine = session.engine
        source = self.add_skeleton(session)
        create_regeneration_shield(
            engine,
            source.ref,
            actor="A",
            reason="disposition witness",
            logical_object_id=source.logical_object_id,
        )
        with patch(
            "quorune.destruction._destruction_disposition",
            return_value=DestructionDisposition.DESTROY,
        ):
            with self.assertRaises(AssertionError):
                self.assertEqual(
                    DestructionDisposition.REGENERATION,
                    prepare_destructions(
                        engine,
                        (request_for_card(source),),
                        cause=DestructionCause.EFFECT,
                        actor="B",
                        reason="disposition mutation witness",
                    ).entries[0].disposition,
                )


def qualified_regeneration_record(text, *, type_line="Creature \u2014 Test"):
    return CardRecord(oracle_id="fixture-qualified-regeneration", name="Qualified Regeneration Witness",
        mana_cost="{2}", mana_value=2, type_line=type_line, oracle_text=text,
        power="2" if "Creature" in type_line else None, toughness="2" if "Creature" in type_line else None,
        loyalty=None, defense=None, colors=(), color_identity=(), keywords=(), produced_mana=(),
        layout="normal", released_at="2026-08-07", legalities={"commander": "legal"}, faces=(), raw={})


class QualifiedRegenerationCompilerTests(unittest.TestCase):
    # CR 701.19a-c: resolution creates one shield for the particular permanent.
    # A bare creature subtype also matches a noncreature Kindred permanent;
    # qualification does not narrow it to creatures or change the shield owner.
    @classmethod
    def setUpClass(cls):
        cls.registry = load_default_capability_registry()

    def compile(self, text, *, type_line="Creature \u2014 Test"):
        return compile_oracle_card(qualified_regeneration_record(text, type_line=type_line),
            capability_registry=self.registry, capability_profile="commander_review")

    def test_qualified_regeneration_reuses_full_direct_permanent_target_contract(self):
        cases = (
            ("{B}: Regenerate target Elf.", "subtypes_any", ["elf"]),
            ("{2}: Regenerate target Samurai.", "subtypes_any", ["samurai"]),
            ("{1}{B}: Regenerate target Zombie you control.", "controller_relation", "you"),
            ("{1}{G}: Regenerate target green creature.", "colors_any", ["G"]),
            ("{1}{G}: Regenerate target creature with a +1/+1 counter on it.", "types_any", ["creature"]),
            ("{2}: Regenerate target Shade, Skeleton, Specter, Spirit, Vampire, Wraith, or Zombie.", "subtypes_any", ["shade", "skeleton", "specter", "spirit", "vampire", "wraith", "zombie"]),
        )
        for text, field, expected in cases:
            with self.subTest(text=text):
                ir = self.compile(text)
                self.assertEqual("exact", ir.status, ir.material_residuals)
                node = ir.faces[0].nodes[0]
                self.assertEqual(({"op": "regenerate", "card": "$target.0"},), node.effects)
                self.assertEqual(expected, node.target_schema[field])
                self.assertIn("permanent.regeneration.fixed_effect", node.capability_dependencies)
                self.assertIn("target.revalidate_resolution", node.capability_dependencies)
                if text.endswith("Samurai."):
                    self.assertNotIn("types_any", node.target_schema)

    def test_other_target_regeneration_retains_a_closed_subtype_and_source_exclusion(self):
        ir = self.compile("{B}: Regenerate another target Goblin.")
        self.assertEqual("exact", ir.status, ir.material_residuals)
        node, = ir.faces[0].nodes
        self.assertEqual(["goblin"], node.target_schema["subtypes_any"])
        self.assertTrue(node.target_schema["source_exclusion"])
        self.assertNotIn("types_any", node.target_schema)
        self.assertIn("permanent.regeneration.fixed_effect", node.capability_dependencies)
        self.assertIn("target.revalidate_resolution", node.capability_dependencies)
        self.assertNotEqual("exact", self.compile("{B}: Regenerate another target player.").status)
        self.assertNotEqual("exact", self.compile("Regenerate another target Goblin.", type_line="Instant").status)

    def test_normalized_regeneration_trigger_retains_its_closed_result_owner(self):
        ir = self.compile("Whenever you cast a Spirit or Arcane spell, regenerate target creature.")
        self.assertEqual("exact", ir.status, ir.material_residuals)
        self.assertIn("permanent.regeneration.fixed_effect", ir.faces[0].nodes[0].capability_dependencies)

    def test_qualified_regeneration_exclusions_dependency_and_omission_mutant(self):
        text = "{1}{B}: Regenerate target Zombie."
        self.assertEqual("exact", self.compile(text).status)
        for body in ("Regenerate target player.", "Regenerate target creature card in a graveyard.",
                     "Regenerate two target Zombies.", "Regenerate target Zombie with power equal to the number of cards in your hand."):
            with self.subTest(body=body):
                ir = self.compile("{1}: " + body)
                self.assertNotEqual("exact", ir.status)
                self.assertTrue(ir.material_residuals)
        raw = read_capability_registry_document(REGISTRY_PATH)
        next(row for row in raw["capabilities"] if row["id"] == "permanent.regeneration.fixed_effect").update(
            status="blocked", blockers=["qualified shield owner unavailable"])
        blocked = compile_oracle_card(qualified_regeneration_record(text), capability_registry=CapabilityRegistry(raw), capability_profile="commander_review")
        self.assertNotEqual("exact", blocked.status)
        with patch("quorune.oracle_ir.fixed_regeneration_effect_template", return_value=None):
            mutant = self.compile(text)
        self.assertNotEqual("exact", mutant.status)


class QualifiedRegenerationRuntimeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from quorune.deck import DeckDefinition, DeckEntry
        cls.temporary = tempfile.TemporaryDirectory()
        path = Path(cls.temporary.name) / "qualified-regeneration.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures/bound-effect-program-cards.json",
            ROOT / "tests/fixtures/qualified-regeneration-cards.json"], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Qualified regeneration", [DeckEntry("Generic Bound Commander", 1, "commander"),
            DeckEntry("Generic Bound Plains", 99)], ["Generic Bound Commander"])

    @classmethod
    def tearDownClass(cls):
        cls.db.close()
        cls.temporary.cleanup()

    import test_bound_effect_programs as _witnesses
    session = _witnesses.BoundEffectProgramRuntimeTests.session
    add = _witnesses.BoundEffectProgramRuntimeTests.add
    ready = _witnesses.BoundEffectProgramRuntimeTests.ready
    checkpoint = _witnesses.BoundEffectProgramRuntimeTests.checkpoint
    resolve = _witnesses.BoundEffectProgramRuntimeTests.resolve
    replay = _witnesses.BoundEffectProgramRuntimeTests.replay

    def assert_whole_admission(self, session, name):
        from quorune.card_programs import bind_card_program_runtime
        from quorune.card_programs.adapters import compile_best_available_card_program
        program = compile_best_available_card_program(self.db, self.db.lookup(name), semantic_registry=session.engine.semantics,
            capability_registry=self.registry, capability_profile="commander_review")
        binding = bind_card_program_runtime(program, capability_registry=self.registry, profile="commander_review")
        self.assertTrue(binding["strict_capability_ready"], binding)

    def test_original_other_target_regeneration_excludes_the_source_and_replays(self):
        cards = (
            (337012, "Mad Auntie", "Boggart Shenanigans", True),
            (337013, "Ezuri, Renegade Leader", "Elvish Mystic", False),
        )
        for seed, name, other, taps_source in cards:
            with self.subTest(card=name):
                session = self.session(seed)
                source = self.add(session.engine, name)
                same_name = self.add(session.engine, name, seat="C", ref="different-source")
                target = self.add(session.engine, other, seat="B")
                nonmatch = self.add(session.engine, "Generic Bound Body", seat="D")
                spell = self.add(session.engine, "Naturalize", zone="hand") if taps_source else None
                self.assert_whole_admission(session, name)
                self.ready(session, source, {"G": 1, "C": 1})
                actions = session.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
                action = next(action for action in actions if action["id"].startswith("activate:" + source.ref + ":")
                              and action.get("target_schema"))
                legal = action["target_schema"]["legal_refs"]
                self.assertIn(same_name.ref, legal)
                self.assertIn(target.ref, legal)
                self.assertNotIn(source.ref, legal)
                self.assertNotIn(nonmatch.ref, legal)
                self.checkpoint(session)
                before = authoritative_state_hash(session.state)
                for principal, target_ref in (("pilot:A", source.ref), ("pilot:A", nonmatch.ref), ("pilot:B", target.ref)):
                    rejected = session.act(principal, {"action_id": action["id"], "targets": [target_ref], "pay": "auto"})
                    self.assertFalse(rejected.ok)
                    self.assertEqual(before, authoritative_state_hash(session.state))
                payment = {"pay": "auto"} if taps_source else {"pay": "manual", "payment": {"G": 1}}
                activated = session.act("pilot:A", {"action_id": action["id"], "targets": [target.ref], **payment})
                self.assertTrue(activated.ok, activated.summary)
                self.assertEqual(taps_source, session.state.cards[source.object_id].tapped)
                self.assertEqual(int(taps_source), session.state.players["A"].mana_pool.get("G", 0))
                session = self.replay(session, load=True)
                self.resolve(session)
                self.assertEqual(0, session.state.cards[source.object_id].regeneration_shields)
                self.assertEqual(1, session.state.cards[target.object_id].regeneration_shields)
                self.assertFalse(session.state.cards[target.object_id].tapped)
                for seat in "ABCD":
                    players = session.packet("pilot:" + seat, full=True)["state"]["players"]
                    public = next(card for card in players["B"]["bf"] if card["id"] == target.ref)
                    self.assertEqual(1, public["regen"])
                if spell is not None:
                    actions = session.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
                    destroy = next(action for action in actions if action.get("card") == spell.ref)
                    cast = session.act("pilot:A", {"action_id": destroy["id"], "targets": [target.ref], "pay": "auto"})
                    self.assertTrue(cast.ok, cast.summary)
                    self.resolve(session)
                    regenerated = session.state.cards[target.object_id]
                    self.assertEqual("battlefield", regenerated.zone)
                    self.assertEqual(0, regenerated.regeneration_shields)
                    self.assertTrue(regenerated.tapped)
                self.replay(session, load=True)

    def test_original_boneknitter_regenerates_foreign_kindred_zombie_and_replays(self):
        session = self.session(337010)
        source = self.add(session.engine, "Boneknitter")
        target = self.add(session.engine, "Generic Kindred Zombie Enchantment", seat="B")
        wrong = self.add(session.engine, "Generic Bound Body", seat="B")
        spell = self.add(session.engine, "Naturalize", zone="hand")
        self.assert_whole_admission(session, source.printed_name)
        action = self.ready(session, source, {"B": 2, "G": 1, "C": 1})
        self.assertIn(target.ref, action["target_schema"]["legal_refs"])
        self.assertNotIn(wrong.ref, action["target_schema"]["legal_refs"])
        self.checkpoint(session)
        before = authoritative_state_hash(session.state)
        for principal, recipient in (("pilot:B", target.ref), ("pilot:A", wrong.ref)):
            rejected = session.act(principal, {"action_id": action["id"], "targets": [recipient], "pay": "auto"})
            self.assertFalse(rejected.ok)
            self.assertEqual(before, authoritative_state_hash(session.state))
        activated = session.act("pilot:A", {"action_id": action["id"], "targets": [target.ref],
            "pay": "manual", "payment": {"B": 1, "C": 1}})
        self.assertTrue(activated.ok, activated.summary)
        self.resolve(session)
        self.assertEqual(1, session.state.cards[target.object_id].regeneration_shields)
        self.assertFalse(session.state.cards[target.object_id].tapped)
        self.assertEqual(1, session.state.players["A"].mana_pool.get("G", 0))
        session = self.replay(session, load=True)
        actions = session.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        action = next(action for action in actions if action.get("card") == spell.ref)
        cast = session.act("pilot:A", {"action_id": action["id"], "targets": [target.ref], "pay": "auto"})
        self.assertTrue(cast.ok, cast.summary)
        self.resolve(session)
        protected = session.state.cards[target.object_id]
        self.assertEqual("battlefield", protected.zone)
        self.assertTrue(protected.tapped)
        self.assertEqual(0, protected.regeneration_shields)
        self.assertEqual("B", protected.controller)
        self.assertEqual("B", protected.owner)
        self.assertEqual("graveyard", session.state.cards[spell.object_id].zone)
        for seat in "ABCD":
            public = session.packet("pilot:" + seat, full=True)["state"]
            row = next(row for row in public["players"]["B"]["bf"] if row["id"] == target.ref)
            self.assertEqual(0, row.get("regen", 0))
        self.replay(session, load=True)

    def test_original_sporeback_counter_target_revalidates_after_hexmage_response(self):
        session = self.session(337011)
        source = self.add(session.engine, "Sporeback Troll")
        source.counters["+1/+1"] = 2
        target = self.add(session.engine, "Generic Bound Body")
        target.counters["+1/+1"] = 1
        remover = self.add(session.engine, "Vampire Hexmage", seat="B")
        self.assert_whole_admission(session, source.printed_name)
        self.assert_whole_admission(session, remover.printed_name)
        action = self.ready(session, source, {"G": 2})
        self.assertIn(target.ref, action["target_schema"]["legal_refs"])
        self.checkpoint(session)
        activated = session.act("pilot:A", {"action_id": action["id"], "targets": [target.ref], "pay": "auto"})
        self.assertTrue(activated.ok, activated.summary)
        self.assertTrue(session.act("pilot:A", {"action_id": "pass"}).ok)
        actions = session.packet("pilot:B", full=True)["decision"]["ctx"]["legal"]["actions"]
        action = next(action for action in actions if action["id"].startswith("activate:" + remover.ref + ":"))
        response = session.act("pilot:B", {"action_id": action["id"], "targets": [target.ref], "pay": "auto"})
        self.assertTrue(response.ok, response.summary)
        for _ in range(12):
            if session.state.cards[target.object_id].counters.get("+1/+1", 0) == 0:
                break
            passed = session.act(session.pending_principals()[0], {"action_id": "pass"})
            self.assertTrue(passed.ok, passed.summary)
        self.assertEqual(0, session.state.cards[target.object_id].counters.get("+1/+1", 0))
        session = self.replay(session, load=True)
        self.resolve(session)
        self.assertEqual(0, session.state.cards[target.object_id].regeneration_shields)
        self.assertEqual("battlefield", session.state.cards[target.object_id].zone)
        self.assertEqual("graveyard", session.state.cards[remover.object_id].zone)
        self.assertEqual(0, session.state.players["A"].mana_pool.get("G", 0))
        self.replay(session, load=True)


class StateBasedReplacementOnlyRuntimeTests(unittest.TestCase):
    register_fixture_cards_on_add = True

    @classmethod
    def setUpClass(cls):
        from quorune.deck import DeckDefinition, DeckEntry
        cls.temporary=tempfile.TemporaryDirectory()
        path=Path(cls.temporary.name)/'state-based-replacement-only.sqlite3'
        build_fixture_database([ROOT/'tests/fixtures/bound-effect-program-cards.json',
            ROOT/'tests/fixtures/regeneration-cards.json'],path)
        cls.db=CardDatabase(path)
        cls.registry=load_default_capability_registry()
        cls.deck=DeckDefinition('Replacement-only stabilization',
            [DeckEntry('Generic Bound Commander',1,'commander'),DeckEntry('Generic Bound Plains',30)],
            ['Generic Bound Commander'])

    @classmethod
    def tearDownClass(cls):
        cls.db.close()
        cls.temporary.cleanup()

    import test_bound_effect_programs as _bound
    session=_bound.BoundEffectProgramRuntimeTests.session
    add=_bound.BoundEffectProgramRuntimeTests.add
    ready=_bound.BoundEffectProgramRuntimeTests.ready
    checkpoint=_bound.BoundEffectProgramRuntimeTests.checkpoint
    resolve=_bound.BoundEffectProgramRuntimeTests.resolve
    replay=_bound.BoundEffectProgramRuntimeTests.replay

    def test_actual_supported_troll_regenerates_after_shock_and_disfigure_before_priority(self):
        from quorune.card_programs import bind_card_program_runtime
        from quorune.card_programs.adapters import compile_best_available_card_program
        from quorune.semantics import SemanticRegistry
        for name in ('Cudgel Troll','Shock','Disfigure'):
            program=compile_best_available_card_program(self.db,self.db.lookup(name),
                semantic_registry=SemanticRegistry(),capability_registry=self.registry,capability_profile='commander_review')
            self.assertTrue(bind_card_program_runtime(program,capability_registry=self.registry,profile='commander_review')['strict_capability_ready'],name)
        session=self.session(527001)
        engine=session.engine
        source=self.add(engine,'Cudgel Troll')
        shock=self.add(engine,'Shock',zone='hand')
        shrink=self.add(engine,'Disfigure',zone='hand')
        private=self.add(engine,'Generic Bound Body',seat='C',zone='hand',ref='sba-private-hand')
        self.ready(session,source,{'G':6,'R':6,'B':6,'C':6})
        self.checkpoint(session)
        def cast(card):
            while session.pending_principals()[0]!='pilot:A':
                self.assertTrue(session.act(session.pending_principals()[0],{'action_id':'pass'}).ok)
            rows=session.packet('pilot:A',full=True)['decision']['ctx']['legal']['actions']
            row=next(r for r in rows if r.get('card')==card.ref and r['id'].startswith('cast:'))
            accepted=session.act('pilot:A',{'action_id':row['id'],'targets':[source.ref],'pay':'auto'})
            self.assertTrue(accepted.ok,accepted.summary)
            self.replay(session,load=True)
            self.resolve(session)
        cast(shock)
        self.assertEqual(2,engine.state.cards[source.object_id].marked_damage)
        while session.pending_principals()[0]!='pilot:A':
            self.assertTrue(session.act(session.pending_principals()[0],{'action_id':'pass'}).ok)
        rows=session.packet('pilot:A',full=True)['decision']['ctx']['legal']['actions']
        row=next(r for r in rows if r['id'].startswith('activate:'+source.ref+':'))
        before=authoritative_state_hash(engine.state)
        self.assertFalse(session.act('pilot:B',{'action_id':row['id'],'pay':'auto'}).ok)
        self.assertEqual(before,authoritative_state_hash(engine.state))
        self.assertTrue(session.act('pilot:A',{'action_id':row['id'],'pay':'auto'}).ok)
        self.resolve(session)
        self.assertEqual(1,engine.state.cards[source.object_id].regeneration_shields)
        cast(shrink)
        current=engine.state.cards[source.object_id]
        self.assertEqual('priority',engine.state.pending_decision.kind)
        self.assertEqual('battlefield',current.zone)
        self.assertTrue(current.tapped)
        self.assertEqual(0,current.marked_damage)
        self.assertEqual(0,current.regeneration_shields)
        self.assertEqual((2,1),(engine._numeric_stat(current.object_id,'power'),engine._numeric_stat(current.object_id,'toughness')))
        self.assertNotIn(private.ref,json.dumps(session.packet('pilot:D',full=True)))
        self.assertIn(private.ref,json.dumps(session.packet('pilot:C',full=True)))
        self.replay(session,load=True)


    def test_nonmoving_regeneration_and_ordinary_protection_plans_preserve_boundaries(self):
        from quorune.state_based_actions import evaluate_state_based_actions
        from quorune.state_based_execution import prepare_state_based_execution, commit_state_based_zone_changes
        for protection in ('regeneration','shield','indestructible'):
            with self.subTest(protection=protection):
                session=self.session(527010+len(protection))
                engine=session.engine
                card=self.add(engine,'Cudgel Troll')
                card.marked_damage=3
                if protection=='regeneration':
                    card.regeneration_shields=1
                elif protection=='shield':
                    card.counters['shield']=1
                else:
                    card.temporary_keywords.append('Indestructible')
                    card.regeneration_shields=1
                batch=evaluate_state_based_actions(permanents=engine._permanent_sba_snapshots(),objects=())
                plan=prepare_state_based_execution(engine,batch)
                self.assertEqual(protection!='indestructible',plan.state_changed)
                if protection=='shield':
                    commit_state_based_zone_changes(engine,plan)
                    self.assertEqual('graveyard',card.zone)
                    continue
                self.assertEqual((),plan.simultaneous_changes)
                if protection=='indestructible':
                    self.assertFalse(engine._stabilize())
                    self.assertEqual(1,card.regeneration_shields)
                    self.assertEqual(3,card.marked_damage)
                else:
                    commit_state_based_zone_changes(engine,plan)
                    if protection=='regeneration':
                        self.assertTrue(card.tapped)
                        self.assertEqual(0,card.marked_damage)
                        self.assertEqual(0,card.regeneration_shields)
                        self.assertEqual('battlefield',card.zone)

    def test_replacement_only_plan_and_commit_omissions_are_killed_by_supported_commands(self):
        import quorune.state_based_execution as owner
        from quorune.errors import StateInvariantError
        original_prepare=owner.prepare_state_based_execution
        def omit_plan(*args,**kwargs):
            plan=original_prepare(*args,**kwargs)
            return replace(plan,state_changed=False) if not plan.simultaneous_changes else plan
        original_commit=owner._commit_state_based_zone_changes
        def omit_commit(host,plan):
            return original_commit(host,plan) if plan.simultaneous_changes else None
        for target,mutation in (('prepare_state_based_execution',omit_plan),('_commit_state_based_zone_changes',omit_commit)):
            with self.subTest(target=target),patch.object(owner,target,side_effect=mutation):
                with self.assertRaises((AssertionError,StateInvariantError)):
                    self.test_actual_supported_troll_regenerates_after_shock_and_disfigure_before_priority()


if __name__ == "__main__":
    unittest.main()
