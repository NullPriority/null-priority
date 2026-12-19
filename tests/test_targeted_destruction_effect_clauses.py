from __future__ import annotations

import copy
from dataclasses import replace
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from common import ROOT, keep_all, make_session, load_fixture_decks
from common import assert_fixture_replays, pass_fixture_stack
from inherited_composition_fixture import InheritedNativeFixture
from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.carddb import CardDatabase
from quorune.compiler.destruction_templates import (
    TargetedDestructionEffectTemplate,
    targeted_destruction_effect_template,
)
from quorune.compiler.direct_target import DirectPermanentTargetSpec
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import (
    compile_oracle_card,
    register_generated_programs,
)
from quorune.rules.capabilities import (
    capability_dependencies_for_node,
    load_default_capability_registry,
)
from quorune.record import authoritative_state_hash, checkpoint_envelope
from quorune.regeneration import create_regeneration_shield
from quorune.rules.destruction_regeneration_capability_shapes import OWNED_TARGET_DESTRUCTION_CAPABILITY
from quorune.semantics import SemanticRegistry
from quorune.targets import owned_permanent_target_schema
from test_controller_creature_keyword_absence import register_card
from scripts.build_test_database import build_fixture_database


def focused_card_database(directory: str) -> CardDatabase:
    database = Path(directory) / "targeted-destruction.sqlite3"
    build_fixture_database(
        [
            ROOT / "tests" / "fixtures" / "scryfall-exact-lists.json",
            ROOT / "tests" / "fixtures" / "targeted-destruction-cards.json",
        ],
        database,
    )
    return CardDatabase(database)


class TargetedDestructionTemplateTests(unittest.TestCase):
    def test_targeted_destruction_template_is_immutable_and_copy_isolated(self):
        template = TargetedDestructionEffectTemplate(
            DirectPermanentTargetSpec(types_any=("creature",))
        )

        self.assertEqual("destroy-target-creature-v2", template.template_id)
        self.assertEqual(
            ({"op": "destroy", "card": "$target.0"},),
            template.effects,
        )
        schema = template.target_schema
        schema["types_any"].append("artifact")
        effects = template.effects
        effects[0]["op"] = "exile"
        self.assertEqual(["creature"], template.target_schema["types_any"])
        self.assertEqual("destroy", template.effects[0]["op"])
        with self.assertRaisesRegex(ValueError, "target"):
            TargetedDestructionEffectTemplate(  # type: ignore[arg-type]
                "creature"
            )

    def test_destruction_whole_clause_parser_accepts_only_closed_direct_targets(self):
        cases = (
            (
                "Destroy target artifact or land.",
                {"types_any": ["artifact", "land"]},
            ),
            (
                "Destroy target artifact, creature, or planeswalker.",
                {"types_any": ["artifact", "creature", "planeswalker"]},
            ),
            (
                "Destroy target Spirit.",
                {"subtypes_any": ["spirit"]},
            ),
            (
                "Destroy target non-Vampire, non-Werewolf, non-Zombie creature.",
                {
                    "types_any": ["creature"],
                    "subtypes_none": ["vampire", "werewolf", "zombie"],
                },
            ),
            (
                "Destroy target nonblack creature.",
                {"types_any": ["creature"], "colors_none": ["B"]},
            ),
            (
                "Destroy target tapped creature.",
                {
                    "types_any": ["creature"],
                    "state_predicate": {
                        "entered_this_turn": False,
                        "tapped": True,
                        "counter_name": None,
                        "minimum_counter_count": None,
                    },
                },
            ),
            (
                "Destroy another target creature.",
                {"types_any": ["creature"], "source_exclusion": True},
            ),
            (
                "Destroy target creature an opponent controls.",
                {
                    "types_any": ["creature"],
                    "controller_relation": "opponent",
                },
            ),
            (
                "Destroy target attacking creature.",
                {
                    "types_any": ["creature"],
                    "combat_state": "attacking",
                },
            ),
        )
        for text, expected in cases:
            with self.subTest(text=text):
                template = targeted_destruction_effect_template(text)
                self.assertIsNotNone(template)
                assert template is not None
                self.assertTrue(expected.items() <= template.target_schema.items())
        for text in (
            "Destroy up to one target creature.",
            "You may destroy target creature.",
            "Destroy target creature or Fictionalship.",
            "Destroy target Spirit or enchantment with an unknown mark.",
            "Destroy all creatures.",
            "Sacrifice target creature.",
        ):
            with self.subTest(text=text):
                self.assertIsNone(
                    targeted_destruction_effect_template(text)
                )
        prohibited = targeted_destruction_effect_template(
            "Destroy target creature. It can't be regenerated."
        )
        self.assertIsNotNone(prohibited)
        assert prohibited is not None
        self.assertTrue(prohibited.regeneration_prohibited)
        self.assertEqual(
            {
                "op": "destroy",
                "card": "$target.0",
                "regeneration_prohibited": True,
            },
            prohibited.effects[0],
        )


class TargetedDestructionCompilerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        cls.db = focused_card_database(cls.temporary.name)
        cls.base = cls.db.lookup("Lightning Greaves")
        cls.capabilities = load_default_capability_registry()

    @classmethod
    def tearDownClass(cls):
        cls.db.close()
        cls.temporary.cleanup()

    def compile(self, oracle_text: str, *, type_line: str = "Instant"):
        return compile_oracle_card(
            replace(
                self.base,
                name="Fixture",
                oracle_text=oracle_text,
                type_line=type_line,
                keywords=(),
                faces=(),
            ),
            capability_registry=self.capabilities,
            capability_profile="commander_review",
        )

    def test_spell_trigger_and_activated_contexts_share_targeted_destruction_lowering(self):
        contexts = (
            (
                "Destroy target artifact or land.",
                "Instant",
                "spell_ability",
                "destroy-target-artifact-or-land-v2",
            ),
            (
                "When this creature enters, destroy target non-Vampire creature.",
                "Creature — Test",
                "triggered_ability",
                "destroy-target-creature-non-vampire-v2",
            ),
            (
                "{2}{B}, {T}: Destroy target nonblack creature.",
                "Creature — Test",
                "activated_ability",
                "destroy-target-creature-non-b-v2",
            ),
        )
        for text, type_line, kind, template_id in contexts:
            with self.subTest(kind=kind, text=text):
                ir = self.compile(text, type_line=type_line)
                node = ir.faces[0].nodes[0]
                self.assertEqual("exact", ir.status)
                self.assertTrue(node.exact)
                self.assertEqual(kind, node.kind)
                self.assertEqual(template_id, node.template_id)
                self.assertEqual(
                    {
                        "permanent.destroy.effect",
                        "target.permanent.characteristic_predicate",
                        "target.revalidate_resolution",
                    },
                    set(node.capability_dependencies)
                    - {
                        "trigger.event.normalized_zone_change",
                        "trigger.placement.apnap",
                    },
                )
                self.assertEqual(text, text[node.span.start : node.span.end])

    def test_unsupported_destruction_variants_remain_material_residuals(self):
        for text in (
            "Destroy target creature or Fictionalship.",
            "Destroy target Spirit or enchantment with an unknown mark.",
            "Destroy target creature. A card destroyed this way can't be regenerated.",
        ):
            with self.subTest(text=text):
                ir = self.compile(text)
                self.assertNotEqual("exact", ir.status)
                self.assertTrue(ir.material_residuals)

    def test_targeted_destruction_shape_mutants_fail_closed(self):
        template = TargetedDestructionEffectTemplate(
            DirectPermanentTargetSpec(
                types_any=("artifact", "creature", "planeswalker")
            )
        )
        self.assertEqual(
            {
                "permanent.destroy.effect",
                "target.permanent.characteristic_predicate",
                "target.revalidate_resolution",
            },
            set(
                capability_dependencies_for_node(
                    effects=template.effects,
                    target_schema=template.target_schema,
                    mechanic_ids=template.mechanics,
                )
            ),
        )
        malformed_effects = (
            ({"op": "destroy", "card": "$target.1"},),
            ({"op": "destroy", "card": "$source"},),
            (
                {
                    "op": "destroy",
                    "card": "$target.0",
                    "reason": "open grammar",
                },
            ),
            ({"op": "move", "card": "$target.0"},),
        )
        for effects in malformed_effects:
            with self.subTest(effects=effects):
                self.assertFalse(
                    capability_dependencies_for_node(
                        effects=effects,
                        target_schema=template.target_schema,
                        mechanic_ids=template.mechanics,
                    )
                )
        malformed_schemas = (
            {**template.target_schema, "zones": ["graveyard"]},
            {**template.target_schema, "count": 2},
            {**template.target_schema, "types_any": ["noncreature"]},
            {
                **template.target_schema,
                "types_any": ["artifact", "creature"],
                "subtypes_any": ["vehicle"],
            },
            {**template.target_schema, "controller": "opponent"},
        )
        for schema in malformed_schemas:
            with self.subTest(schema=schema):
                self.assertFalse(
                    capability_dependencies_for_node(
                        effects=template.effects,
                        target_schema=schema,
                        mechanic_ids=template.mechanics,
                    )
                )
        self.assertFalse(
            capability_dependencies_for_node(
                effects=template.effects,
                target_schema=template.target_schema,
                mechanic_ids=("cr-115-targets",),
            )
        )

    def test_generated_direct_target_program_is_capability_closed(self):
        registry = SemanticRegistry(include_builtin_packs=False)
        result = register_generated_programs(
            self.db,
            registry,
            (
                self.db.lookup("Murder"),
                self.db.lookup("Demolish"),
                self.db.lookup("Victim of Night"),
            ),
            capability_registry=self.capabilities,
            capability_profile="commander_review",
            promote_exact_effect_programs=True,
        )
        programs = [program for program in registry.programs() if program.effects]
        self.assertEqual(3, result["exact_effect_programs_promoted"])
        self.assertEqual(3, len(programs))
        self.assertEqual({"trusted"}, {program.trust_level for program in programs})
        self.assertTrue(
            all(
                {
                    "permanent.destroy.effect",
                    "target.revalidate_resolution",
                }.issubset(program.capability_dependencies)
                for program in programs
            )
        )
        self.assertEqual(
            2,
            sum(
                "target.permanent.characteristic_predicate"
                in program.capability_dependencies
                for program in programs
            ),
        )

    def test_targeted_destruction_parser_mutation_is_killed(self):
        def assert_demolish_is_exact() -> None:
            ir = self.compile("Destroy target artifact or land.")
            self.assertEqual("exact", ir.status)
            self.assertEqual(
                "destroy-target-artifact-or-land-v2",
                ir.faces[0].nodes[0].template_id,
            )

        assert_demolish_is_exact()
        with patch(
            "quorune.compiler.direct_target.direct_permanent_target_spec",
            return_value=None,
        ):
            with self.assertRaises(AssertionError):
                assert_demolish_is_exact()


class TargetedDestructionRuntimeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        cls.db = focused_card_database(cls.temporary.name)
        cls.mishra, cls.zimone = load_fixture_decks(cls.db)

    @classmethod
    def tearDownClass(cls):
        cls.db.close()
        cls.temporary.cleanup()

    def session_with_demolish(self, *, seed: int):
        deck = copy.deepcopy(self.mishra)
        next(entry for entry in deck.entries if entry.board == "mainboard").name = (
            "Demolish"
        )
        session = make_session(
            self.db,
            deck,
            self.zimone,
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
    def card(engine, *, owner: str, name: str):
        return next(
            card
            for card in engine.state.cards.values()
            if card.owner == owner and card.printed_name == name
        )

    @staticmethod
    def permanent(engine, *, owner: str, required_type: str, exclude=()):
        return next(
            card
            for card in engine.state.cards.values()
            if card.owner == owner
            and (record := engine.card_record(card)) is not None
            and required_type in record.type_line.casefold()
            and all(value not in record.type_line.casefold() for value in exclude)
        )

    @staticmethod
    def prepare_main(session, source):
        engine = session.engine
        engine.move_card(source.object_id, "hand", controller="A", log=False)
        engine.state.active_player = "A"
        engine.state.started = True
        engine.state.phase = "precombat_main"
        engine.state.step = "main"
        engine.state.players["A"].mana_pool.update({"C": 3, "R": 1})
        engine._grant_priority("A")
        engine.pump()
        session.initial_checkpoint = checkpoint_envelope(engine.state)
        session.commands.clear()
        session.decisions.clear()

    @staticmethod
    def cast_action(session, source):
        return next(
            action
            for action in session.packet("pilot:A", full=True)["decision"]["ctx"][
                "legal"
            ]["actions"]
            if action["id"] == f"cast:{source.ref}"
        )

    @staticmethod
    def pass_stack(session):
        pass_fixture_stack(session)

    def assert_replays(self, session, label: str):
        assert_fixture_replays(self, session, self.db, label)

    def test_compiled_union_destruction_offer_command_resolution_and_replay(self):
        session = self.session_with_demolish(seed=811601)
        engine = session.engine
        source = self.card(engine, owner="A", name="Demolish")
        artifact = self.card(engine, owner="B", name="Sol Ring")
        land = self.permanent(engine, owner="B", required_type="land")
        creature = self.permanent(engine, owner="B", required_type="creature")
        for card in (artifact, land, creature):
            engine.move_card(card.object_id, "battlefield", controller="B", log=False)
        self.prepare_main(session, source)

        action = self.cast_action(session, source)
        legal_refs = set(action["target_schema"]["legal_refs"])
        self.assertTrue({artifact.ref, land.ref}.issubset(legal_refs))
        self.assertNotIn(creature.ref, legal_refs)
        for seat in "BCD":
            self.assertNotIn(
                action["id"],
                str(session.packet(f"pilot:{seat}", full=True)),
            )

        before = authoritative_state_hash(engine.state)
        rejected = session.act(
            "pilot:A",
            {
                "action_id": action["id"],
                "targets": [creature.ref],
                "pay": "manual",
                "payment": {"C": 3, "R": 1},
            },
        )
        self.assertFalse(rejected.ok)
        self.assertEqual(before, authoritative_state_hash(engine.state))
        source = engine.state.cards[source.object_id]
        artifact = engine.state.cards[artifact.object_id]
        land = engine.state.cards[land.object_id]
        creature = engine.state.cards[creature.object_id]

        action = self.cast_action(session, source)
        accepted = session.act(
            "pilot:A",
            {
                "action_id": action["id"],
                "targets": [artifact.ref],
                "pay": "manual",
                "payment": {"C": 3, "R": 1},
            },
        )
        self.assertTrue(accepted.ok, accepted.summary)
        self.pass_stack(session)

        self.assertEqual("graveyard", artifact.zone)
        self.assertEqual("graveyard", source.zone)
        self.assertEqual("battlefield", land.zone)
        self.assertEqual("battlefield", creature.zone)
        self.assert_replays(session, "typed-union-destruction")

    def test_compiled_union_destruction_respects_indestructible(self):
        session = self.session_with_demolish(seed=811602)
        engine = session.engine
        source = self.card(engine, owner="A", name="Demolish")
        target = self.card(engine, owner="C", name="Darksteel Citadel")
        engine.move_card(target.object_id, "battlefield", controller="C", log=False)
        self.prepare_main(session, source)

        action = self.cast_action(session, source)
        self.assertIn(target.ref, action["target_schema"]["legal_refs"])
        accepted = session.act(
            "pilot:A",
            {
                "action_id": action["id"],
                "targets": [target.ref],
                "pay": "manual",
                "payment": {"C": 3, "R": 1},
            },
        )
        self.assertTrue(accepted.ok, accepted.summary)
        self.pass_stack(session)

        self.assertEqual("battlefield", target.zone)
        self.assertIn(
            "permanent.destroy.prohibited",
            [event.code for event in engine.state.events],
        )
        self.assert_replays(session, "typed-union-indestructible")


STAFF = "Staff of Compleation"
SCEPTER = "Despotic Scepter"


class OwnedPermanentDestructionTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        path = Path(cls.temporary.name) / "owned-permanent-destruction.sqlite3"
        fixtures = ROOT / "tests/fixtures"
        build_fixture_database([
            fixtures / "bound-effect-program-cards.json",
            fixtures / "event-damage-source-cards.json",
            fixtures / "owned-permanent-destruction-cards.json",
        ], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Owned permanent destruction", [
            DeckEntry("Generic Bound Commander", 1, "commander"),
            DeckEntry("Generic Bound Plains", 30),
        ], ["Generic Bound Commander"])

    def owned_activation(self, game, source):
        abilities = game.engine._activated_abilities(game.state.cards[source.object_id])
        return next(ability for ability in abilities if ability.effect_text.startswith("Destroy "))

    def activate(self, game, source, ability, **fields):
        self.priority(game, "A")
        result = game.act("pilot:A", {"action_id": f"activate:{source.ref}:{ability.ability_id}",
                                      "pay": "auto", **fields})
        self.assertTrue(result.ok, result.summary)

    def test_owned_destruction_requires_exact_scope_and_printed_regeneration_rider(self):
        for name, clauses in ((STAFF, 5), (SCEPTER, 1)):
            with self.subTest(name=name):
                record = self.db.lookup(name)
                ir = compile_oracle_card(record, capability_registry=self.registry, capability_profile="commander_review")
                self.assertEqual("exact", ir.status, ir.material_residuals)
                face, = ir.faces
                self.assertEqual(clauses, len(face.nodes))
                first = face.nodes[0]
                self.assertEqual(owned_permanent_target_schema(), first.target_schema)
                self.assertIn(OWNED_TARGET_DESTRUCTION_CAPABILITY, first.capability_dependencies)
                binding, runtime_registry = register_card(self.db, self.registry, name)
                self.assertTrue(binding["strict_capability_ready"], binding)
                program, = (item for item in runtime_registry.programs_for_oracle(record.oracle_id)
                            if OWNED_TARGET_DESTRUCTION_CAPABILITY in item.capability_dependencies)
                self.assertIs(program.effects[0].get("regeneration_prohibited", False), name == SCEPTER)
                modes = [
                    {"target_schema": {**program.target_schema, "owner_relation": "any"}},
                    {"target_schema": {**program.target_schema, "controller_relation": "you"}},
                    {"effects": ({"op": "destroy", "card": "$target.1"},)},
                ]
                if name == SCEPTER:
                    modes.append({"effects": ({"op": "destroy", "card": "$target.0"},)})
                for mutation in modes:
                    result = bind_semantic_program_runtime(
                        replace(program, **mutation), capability_registry=self.registry, profile="commander_review",
                    )
                    self.assertFalse(result["strict"], result)
                deps = tuple(dependency for dependency in program.capability_dependencies
                             if dependency != OWNED_TARGET_DESTRUCTION_CAPABILITY)
                refused = bind_semantic_program_runtime(
                    replace(program, capability_dependencies=deps,
                            capability_closure=self.registry.closure(deps, profile="commander_review").to_dict()),
                    capability_registry=self.registry, profile="commander_review",
                )
                self.assertIn("capability:undeclared_runtime_dependency:" + OWNED_TARGET_DESTRUCTION_CAPABILITY,
                              refused["blockers"])
                with patch("_quorune_rules_native.DestructionShapes.node", return_value=()):
                    omitted = compile_oracle_card(record, capability_registry=self.registry,
                                                  capability_profile="commander_review")
                    self.assertTrue(omitted.material_residuals)

    def test_staff_destroys_owned_foreign_controlled_permanent_and_keeps_all_paid_abilities(self):
        game = self.session(110_119_061)
        staff = self.add(game.engine, STAFF)
        owned = self.add(game.engine, "Grizzly Bears", ref="staff-owned")
        foreign = self.add(game.engine, "Grizzly Bears", seat="B", ref="staff-foreign")
        private = self.add(game.engine, "Unsummon", zone="hand", seat="D", ref="staff-private-d")
        staff.counters["charge"] = 1
        game.engine.change_control(owned.object_id, "B")
        game.engine.change_control(foreign.object_id, "A")
        self.assert_closed(game, staff)
        self.prepare(game, mana={"C": 15})
        self.checkpoint(game)

        abilities = sorted(game.engine._activated_abilities(staff), key=lambda ability: ability.line_index)
        destroy, mana, proliferate, draw, untap = abilities
        self.assertEqual([(True, 1), (True, 2), (True, 3), (True, 4), (False, 0)],
                         [(item.tap_source, item.life_payment) for item in abilities])
        self.assertEqual({"GENERIC": 5}, {symbol: count for symbol, count in untap.mana.items() if count})
        self.assertTrue(mana.mana_ability)
        action = next(row for row in game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
                      if row["id"] == f"activate:{staff.ref}:{destroy.ability_id}")
        legal = action["target_schema"]["legal_refs"]
        self.assertIn(owned.ref, legal)
        self.assertIn(staff.ref, legal)
        self.assertNotIn(foreign.ref, legal)
        self.assertNotIn(private.ref, str(game.packet("pilot:A", full=True)))
        before = authoritative_state_hash(game.state)
        rejected = game.act("pilot:A", {"action_id": action["id"], "targets": [foreign.ref], "pay": "auto"})
        self.assertFalse(rejected.ok)
        self.assertEqual(before, authoritative_state_hash(game.state))

        self.activate(game, staff, destroy, targets=[owned.ref])
        self.assertEqual(39, game.state.players["A"].life)
        self.assertTrue(game.state.cards[staff.object_id].tapped)
        self.assertEqual("battlefield", game.state.cards[owned.object_id].zone)
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        self.assertIn(owned.object_id, game.state.players["A"].zones["graveyard"])
        self.assertEqual("battlefield", game.state.cards[foreign.object_id].zone)

        self.activate(game, staff, untap)
        self.assertIsNone(self.resolve(game))
        self.assertFalse(game.state.cards[staff.object_id].tapped)
        self.activate(game, staff, mana, mana_output={"G": 1})
        self.assertEqual(1, game.state.players["A"].mana_pool["G"])
        self.assertFalse(game.state.stack)
        self.assertEqual(37, game.state.players["A"].life)
        self.activate(game, staff, untap)
        self.assertIsNone(self.resolve(game))

        self.activate(game, staff, proliferate)
        decision = self.resolve(game)
        self.assertEqual(["A"], decision.actors)
        result = game.act("pilot:A", {"action_id": "choose", "objects": [staff.ref], "plan": "PROLIFERATE"})
        self.assertTrue(result.ok, result.summary)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(2, game.state.cards[staff.object_id].counters["charge"])
        self.assertEqual(34, game.state.players["A"].life)
        self.activate(game, staff, untap)
        self.assertIsNone(self.resolve(game))
        hand_count = len(game.state.players["A"].zones["hand"])
        self.activate(game, staff, draw)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(hand_count + 1, len(game.state.players["A"].zones["hand"]))
        self.assertEqual(30, game.state.players["A"].life)
        self.replay(game, load=True)

    def test_owned_target_that_leaves_and_returns_is_illegal_without_refund(self):
        game = self.session(400_608_061)
        staff = self.add(game.engine, STAFF)
        owned = self.add(game.engine, "Grizzly Bears")
        blink = self.add(game.engine, "Momentary Blink", seat="B", zone="hand")
        game.engine.change_control(owned.object_id, "B")
        self.add(game.engine, "Island", seat="B")
        self.add(game.engine, "Generic Bound Plains", seat="B")
        for card in (staff, blink):
            self.assert_closed(game, card)
        self.prepare(game)
        self.checkpoint(game)
        self.activate(game, staff, self.owned_activation(game, staff), targets=[owned.ref])
        original = game.state.cards[owned.object_id].logical_object_id
        self.cast(game, "B", blink, [owned.ref])
        self.resolve_top(game)
        after = game.state.cards[owned.object_id]
        self.assertNotEqual(original, after.logical_object_id)
        self.assertEqual(("A", "battlefield"), (after.owner, after.zone))
        self.assertIsNone(self.resolve(game))
        self.assertEqual("battlefield", game.state.cards[owned.object_id].zone)
        self.assertTrue(game.state.cards[staff.object_id].tapped)
        self.assertEqual(39, game.state.players["A"].life)
        self.replay(game, load=True)

    def test_scepter_ignores_regeneration_while_staff_consumes_it(self):
        for index, name in enumerate((STAFF, SCEPTER)):
            with self.subTest(name=name):
                game = self.session(701_019_061 + index)
                source = self.add(game.engine, name)
                owned = self.add(game.engine, "Grizzly Bears")
                game.engine.change_control(owned.object_id, "B")
                create_regeneration_shield(game.engine, owned.ref, actor="B",
                                           reason="prepared ordinary regeneration effect",
                                           logical_object_id=owned.logical_object_id)
                self.assert_closed(game, source)
                self.prepare(game)
                self.checkpoint(game)
                self.activate(game, source, self.owned_activation(game, source), targets=[owned.ref])
                self.assertIsNone(self.resolve(game))
                result = game.state.cards[owned.object_id]
                if name == STAFF:
                    self.assertEqual(("battlefield", True, 0), (result.zone, result.tapped, result.regeneration_shields))
                    self.assertEqual(39, game.state.players["A"].life)
                else:
                    self.assertIn(owned.object_id, game.state.players["A"].zones["graveyard"])
                    self.assertEqual(40, game.state.players["A"].life)
                self.replay(game, load=True)

    def test_prw2_attached_destruction_regeneration_prohibition(self):
        from quorune.attachment_references import AttachmentReferenceKind, AttachmentReferenceSpec
        from quorune.rules.destruction_regeneration_capability_shapes import (
            targeted_destruction_node_capabilities,
        )

        ref = AttachmentReferenceSpec(AttachmentReferenceKind.ENCHANTED, "creature").to_dict()
        ordinary = ({"op": "destroy", "card": ref},)
        prohibited = ({"op": "destroy", "card": ref, "regeneration_prohibited": True},)

        self.assertEqual(
            ("permanent.destroy.effect", "attachment.reference.current_or_lki"),
            targeted_destruction_node_capabilities(
                effects=ordinary, target_schema=None, mechanic_ids=("destroy",),
            ),
        )
        self.assertEqual(
            (
                "permanent.destroy.effect",
                "attachment.reference.current_or_lki",
                "permanent.destroy.regeneration_prohibition",
            ),
            targeted_destruction_node_capabilities(
                effects=prohibited,
                target_schema=None,
                mechanic_ids=("destroy", "regeneration-prohibition"),
            ),
        )
        # Equipped sibling (Wooden Stake) works identically.
        equip_ref = AttachmentReferenceSpec(AttachmentReferenceKind.EQUIPPED, "creature").to_dict()
        self.assertEqual(
            (
                "permanent.destroy.effect",
                "attachment.reference.current_or_lki",
                "permanent.destroy.regeneration_prohibition",
            ),
            targeted_destruction_node_capabilities(
                effects=({"op": "destroy", "card": equip_ref, "regeneration_prohibited": True},),
                target_schema=None,
                mechanic_ids=("destroy", "regeneration-prohibition"),
            ),
        )
        # Fail-closed boundaries: mechanic/field mismatches, non-True values, extra fields, malformed ref.
        for effects, mechanics in (
            (prohibited, ("destroy",)),
            (ordinary, ("destroy", "regeneration-prohibition")),
            (({"op": "destroy", "card": ref, "regeneration_prohibited": False},), ("destroy",)),
            (({"op": "destroy", "card": ref, "regeneration_prohibited": False},), ("destroy", "regeneration-prohibition")),
            (({"op": "destroy", "card": ref, "regeneration_prohibited": 1},), ("destroy", "regeneration-prohibition")),
            (({"op": "destroy", "card": ref, "regeneration_prohibited": True, "extra": 1},), ("destroy", "regeneration-prohibition")),
            (({"op": "destroy", "card": {"kind": "bogus"}, "regeneration_prohibited": True},), ("destroy", "regeneration-prohibition")),
        ):
            with self.subTest(effects=effects, mechanics=mechanics):
                self.assertEqual(
                    (),
                    targeted_destruction_node_capabilities(
                        effects=effects, target_schema=None, mechanic_ids=mechanics,
                    ),
                )


if __name__ == "__main__":
    unittest.main()
