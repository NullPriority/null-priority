from __future__ import annotations
import native_database_fixture as native_fixture
import scenario_protocol_fixture as scenario
from quorune.rules.capabilities import read_capability_registry_document

import copy
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from common import reset_rules_fixture_session
from common import ROOT, assert_fixture_replays, keep_all, make_session, load_fixture_decks
from common import minimal_card_record
from damage_replacement_support import quantity_descriptor
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase, CardRecord
from quorune.compiler.creature_power_damage_templates import (
    fixed_creature_power_damage_effect_template,
)
from quorune.creature_power_damage import (
    capture_creature_power_damage_source_lki,
)
from quorune.creature_power_damage_model import (
    CREATURE_POWER_DAMAGE_CAPABILITY,
    CREATURE_POWER_DAMAGE_LKI_CONTEXT,
    CREATURE_POWER_DAMAGE_MECHANIC,
    CREATURE_POWER_DAMAGE_OPERATION,
    OCCURRENCE_POWER_DAMAGE_CONTEXT,
)
from quorune.deck import DeckDefinition, DeckEntry
from quorune.damage_modifier_state import DamagePreventionScope
from quorune.damage_prevention import (
    DamageModifierDuration,
    DamagePreventionShield,
    DamageSubject,
    PreventionDamageKind,
    PreventionMode,
    PreventionRecipientKind,
)
from quorune.errors import GameRuleError
from quorune.model import CardInstance
from quorune.oracle_ir import compile_oracle_card, register_generated_programs
from quorune.record import (
    authoritative_state_hash,
    checkpoint_envelope,
    replay_record,
)
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry
from quorune.rules.creature_power_damage_capability_shapes import (
    fixed_creature_power_damage_node_capabilities,
)
from quorune.semantics import SemanticProgram
from quorune.session import CommanderSession
from scripts.build_test_database import build_fixture_database
from native_database_fixture import native_database_teardown
from capability_registry_support import load_trusted_registry
from card_setup_support import make_battlefield_card_instance
from engine_advance_support import reset_session_checkpoint_and_logs, set_phase_step


REGISTRY_PATH = ROOT / "quorune" / "rules" / "capability-registry.json"
FIXTURE_PATH = (
    ROOT / "tests" / "fixtures" / "fixed-creature-power-damage-cards.json"
)


def runtime_fixture_card(
    *,
    oracle_id: str,
    name: str,
    mana_cost: str,
    mana_value: float,
    type_line: str,
    oracle_text: str,
    power: str | None = None,
    toughness: str | None = None,
) -> dict:
    return {
        "oracle_id": oracle_id,
        "name": name,
        "mana_cost": mana_cost,
        "cmc": mana_value,
        "type_line": type_line,
        "oracle_text": oracle_text,
        "power": power,
        "toughness": toughness,
        "loyalty": None,
        "defense": None,
        "colors": ["G"],
        "color_identity": ["G"],
        "keywords": [],
        "produced_mana": [],
        "layout": "normal",
        "released_at": "2026-01-01",
        "legalities": {
            "commander": "legal",
            "duel": "legal",
            "legacy": "legal",
            "vintage": "legal",
        },
        "faces": [],
    }


RUNTIME_CREATURE_ONLY_BITE_CARDS = (
    runtime_fixture_card(
        oracle_id="00000000-0000-4000-8000-000000000506",
        name="Targeted Creature Bite",
        mana_cost="{1}{G}",
        mana_value=2.0,
        type_line="Sorcery",
        oracle_text=(
            "Target creature you control deals damage equal to its power to "
            "target creature an opponent controls."
        ),
    ),
    runtime_fixture_card(
        oracle_id="00000000-0000-4000-8000-000000000507",
        name="Source Creature Bite",
        mana_cost="{2}{G}",
        mana_value=3.0,
        type_line="Creature — Beast",
        oracle_text=(
            "{T}: This creature deals damage equal to its power to target "
            "creature an opponent controls."
        ),
        power="3",
        toughness="3",
    ),
)


def trusted_registry(value: dict | None = None) -> CapabilityRegistry:
    return load_trusted_registry(value, registry_path=REGISTRY_PATH)


def card_record(text: str, *, type_line: str = "Sorcery") -> CardRecord:
    is_creature = "Creature" in type_line
    return minimal_card_record(
        oracle_id="00000000-0000-4000-8000-000000000402",
        name="Power Damage Fixture",
        mana_cost="{1}{G}",
        mana_value=2.0,
        type_line=type_line,
        oracle_text=text,
        power="3" if is_creature else None,
        toughness="3" if is_creature else None,
        colors=("G",),
        color_identity=("G",),
    )


class FixedCreaturePowerDamageCompilerTests(unittest.TestCase):
    def setUp(self) -> None:
        self.registry_value = read_capability_registry_document(REGISTRY_PATH)
        self.capabilities = trusted_registry(self.registry_value)

    def compile(self, text: str, *, type_line: str = "Sorcery", registry=None):
        return compile_oracle_card(
            card_record(text, type_line=type_line),
            capability_registry=registry or self.capabilities,
            capability_profile="commander_review",
        )

    def test_alternate_subtype_fight_binds_another_controlled_fighter(self):
        from copy import deepcopy

        text = "Another target Wolf or Werewolf you control fights target creature you don't control."
        template = fixed_creature_power_damage_effect_template(text, card_name="Fight Witness")
        schema = template.target_schema
        first, other = schema["groups"]
        self.assertEqual(["wolf", "werewolf"], first["subtypes_any"])
        self.assertNotIn("types_any", first)
        self.assertTrue(first["source_exclusion"])
        self.assertEqual("you", first["controller_relation"])
        self.assertEqual("opposing_controller", other["controller_relation"])
        self.assertTrue(fixed_creature_power_damage_node_capabilities(
            effects=template.effects, target_schema=schema, mechanic_ids=template.mechanics,
        ))
        for change in ({"source_exclusion": False}, {"controller_relation": "any"}, {"types_any": ["creature"]}):
            mutated = deepcopy(schema)
            mutated["groups"][0].update(change)
            self.assertFalse(fixed_creature_power_damage_node_capabilities(
                effects=template.effects, target_schema=mutated, mechanic_ids=template.mechanics,
            ))
        self.assertIsNone(fixed_creature_power_damage_effect_template(
            text.replace("Another target", "Up to one target"), card_name="Fight Witness",
        ))

    def test_targeted_self_damage_requires_one_current_creature_slot(self):
        text = "Target creature deals damage to itself equal to its power."
        template = fixed_creature_power_damage_effect_template(text, card_name="Power Damage Fixture")
        effect, = template.effects
        self.assertEqual(("bite", "$target.0", "$target.0", None), (
            effect["kind"], effect["source"], effect["target"], effect["source_lki"],
        ))
        self.assertEqual("exact", self.compile(text).status)
        for unsafe in (
            {**effect, "target_must_be_creature": 1},
            {**effect, "kind": "fight"},
            {**effect, "schema_version": 2, "power_multiplier": 2},
        ):
            self.assertEqual((), fixed_creature_power_damage_node_capabilities(
                effects=(unsafe,), target_schema=template.target_schema, mechanic_ids=template.mechanics,
            ))
        group, = template.target_schema["groups"]
        for altered in ({**group, "count": True}, {**group, "types_any": ["artifact"]}):
            self.assertEqual((), fixed_creature_power_damage_node_capabilities(
                effects=template.effects, target_schema={"groups": [altered]}, mechanic_ids=template.mechanics,
            ))
        for near in (
            "Target artifact deals damage to itself equal to its power.",
            "Target creature deals damage to itself equal to twice its power.",
        ):
            self.assertIsNone(fixed_creature_power_damage_effect_template(near, card_name="Power Damage Fixture"))

    def test_fixed_creature_power_damage_compiles_across_supported_contexts(self):
        cases = (
            (
                "Target creature you control fights target creature an opponent controls.",
                "Sorcery",
                "fixed-target-creature-fight-v1",
            ),
            (
                "When this creature enters, this creature fights another target creature.",
                "Creature — Beast",
                "fixed-source-creature-fight-v1",
            ),
            (
                "When this creature enters, you may have it fight target creature you don't control.",
                "Creature — Beast",
                "fixed-optional-fixed-source-creature-fight-v1",
            ),
            (
                "{T}: This creature deals damage equal to its power to any target.",
                "Creature — Archer",
                "fixed-source-creature-power-damage-v1",
            ),
            (
                "Target creature you control deals damage equal to its power to any other target.",
                "Instant",
                "fixed-target-creature-power-damage-v1",
            ),
            (
                "Target creature you control deals damage equal to its power "
                "to target creature an opponent controls.",
                "Sorcery",
                "fixed-target-creature-power-damage-v1",
            ),
            (
                "{T}: This creature deals damage equal to its power to "
                "target creature an opponent controls.",
                "Creature — Beast",
                "fixed-source-creature-power-damage-v1",
            ),
            (
                "Target blocking creature fights another target blocking creature.",
                "Instant",
                "fixed-target-blocking-creature-fight-v1",
            ),
        )
        for text, type_line, template_id in cases:
            with self.subTest(text=text):
                compiled = self.compile(text, type_line=type_line)
                self.assertEqual("exact", compiled.status, compiled.material_residuals)
                node = next(
                    node
                    for face in compiled.faces
                    for node in face.nodes
                    if CREATURE_POWER_DAMAGE_MECHANIC in node.mechanics
                )
                self.assertEqual(template_id, node.template_id)
                self.assertTrue(node.exact)
                self.assertIn(
                    CREATURE_POWER_DAMAGE_CAPABILITY,
                    node.capability_closure,
                )

    def test_occurrence_power_damage_requires_its_sealed_source_and_single_target(self):
        text = "Whenever another creature you control dies, it deals damage equal to its power to target player or planeswalker."
        ir = self.compile(text, type_line="Creature — Spirit")
        self.assertEqual("exact", ir.status)
        node, = [node for node in ir.faces[0].nodes if node.kind == "triggered_ability"]
        effect, = node.effects
        self.assertEqual(3, effect["schema_version"])
        self.assertEqual("$context.card", effect["source"])
        self.assertEqual(f"$context.{OCCURRENCE_POWER_DAMAGE_CONTEXT}", effect["source_lki"])
        self.assertEqual("player_or_planeswalker", node.target_schema["predicate"])
        mechanics = (CREATURE_POWER_DAMAGE_MECHANIC, "cr-115-targets", "cr-120-damage")
        for fields in ({"source": "$source"}, {"source_lki": None}, {"target": "$target.1"}, {"schema_version": 2}):
            self.assertEqual((), fixed_creature_power_damage_node_capabilities(
                effects=({**effect, **fields},), target_schema=node.target_schema, mechanic_ids=mechanics,
            ))
        foreign_chooser = (
            "Whenever a creature enters, that creature's controller may have it deal damage "
            "equal to its power to any target of their choice."
        )
        self.assertNotEqual("exact", self.compile(foreign_chooser, type_line="Enchantment").status)
        self.assertEqual("exact", self.compile(
            "Whenever another creature enters, it deals damage equal to its power to any target.",
            type_line="Enchantment",
        ).status)

    def test_compiler_and_capability_descriptor_matrix_is_consistent(self):
        cases = (
            (
                "Target creature you control fights target creature an "
                "opponent controls.",
                "fight",
                True,
            ),
            (
                "Target creature you control deals damage equal to its power "
                "to target creature an opponent controls.",
                "bite",
                True,
            ),
            (
                "Target creature you control deals damage equal to its power "
                "to any target.",
                "bite",
                False,
            ),
        )
        for text, kind, creature_only in cases:
            with self.subTest(kind=kind, creature_only=creature_only):
                template = fixed_creature_power_damage_effect_template(
                    text,
                    card_name="Power Damage Fixture",
                )
                self.assertIsNotNone(template)
                assert template is not None
                effect = template.effects[-1]
                self.assertEqual(kind, effect["kind"])
                self.assertIs(creature_only, effect["target_must_be_creature"])
                self.assertIn(
                    CREATURE_POWER_DAMAGE_CAPABILITY,
                    fixed_creature_power_damage_node_capabilities(
                        effects=template.effects,
                        target_schema=template.target_schema,
                        mechanic_ids=template.mechanics,
                    ),
                )

    def test_fixed_prep_fight_sequences_share_target_roles(self):
        cases = (
            (
                "Target green creature you control gets +2/+2 until end of turn. "
                "It fights target green creature an opponent controls.",
                "modify_stats_until_end_of_turn",
                "continuous.resolution.fixed_characteristics_until_end_of_turn",
            ),
            (
                "Put two +1/+1 counters on target Beast creature you control. "
                "Then that creature fights up to one target creature you don't control.",
                "place_counters",
                "counter.producer.fixed_effect",
            ),
        )
        for text, prep_operation, prep_capability in cases:
            with self.subTest(text=text):
                compiled = self.compile(text)
                self.assertEqual("exact", compiled.status, compiled.material_residuals)
                node = compiled.faces[0].nodes[0]
                self.assertEqual(prep_operation, node.effects[0]["op"])
                self.assertEqual(CREATURE_POWER_DAMAGE_OPERATION, node.effects[1]["op"])
                self.assertEqual("$target.0", node.effects[0]["card"])
                self.assertEqual("$target.0", node.effects[1]["source"])
                self.assertEqual("$target.1", node.effects[1]["target"])
                self.assertTrue(node.target_schema["globally_distinct"])
                self.assertIn(prep_capability, node.capability_dependencies)

    def test_unsupported_creature_power_wording_and_shape_mutations_fail_closed(self):
        unsupported = (
            "Target creature you control fights a random creature.",
            "Target creature you control deals damage equal to its toughness to any target.",
            "Target creature you control deals damage equal to three times its power to any target.",
            "Target creature you control deals damage equal to its power divided as you choose among any number of targets.",
            "It deals damage equal to its power to any target.",
            "Whenever another creature enters, it deals damage equal to its power divided as you choose among any number of targets.",
            "Return target creature card from your graveyard to the battlefield. When you do, it fights target creature.",
        )
        for text in unsupported:
            with self.subTest(text=text):
                compiled = self.compile(text)
                self.assertNotEqual("exact", compiled.status)
                self.assertTrue(compiled.material_residuals)

        template = fixed_creature_power_damage_effect_template(
            "Target creature you control fights target creature an opponent controls.",
            card_name="Power Damage Fixture",
        )
        self.assertIsNotNone(template)
        assert template is not None
        self.assertIn(
            CREATURE_POWER_DAMAGE_CAPABILITY,
            fixed_creature_power_damage_node_capabilities(
                effects=template.effects,
                target_schema=template.target_schema,
                mechanic_ids=template.mechanics,
            ),
        )
        mutations = (
            ({**template.effects[0], "kind": "bite"}, template.target_schema),
            ({**template.effects[0], "target": "$target.0"}, template.target_schema),
            ({**template.effects[0], "source_lki": {}}, template.target_schema),
            (template.effects[0], {**template.target_schema, "globally_distinct": False}),
        )
        for effect, schema in mutations:
            with self.subTest(effect=effect, schema=schema):
                self.assertEqual(
                    (),
                    fixed_creature_power_damage_node_capabilities(
                        effects=(effect,),
                        target_schema=schema,
                        mechanic_ids=template.mechanics,
                    ),
                )

        blocked = copy.deepcopy(self.registry_value)
        dependency = next(
            row
            for row in blocked["capabilities"]
            if row["id"] == "target.revalidate_resolution"
        )
        dependency["status"] = "blocked"
        compiled = self.compile(
            "Target creature you control fights target creature an opponent controls.",
            registry=trusted_registry(blocked),
        )
        self.assertNotEqual("exact", compiled.status)

    def test_another_power_damage_recipient_excludes_the_dealing_creature(self):
        direct = fixed_creature_power_damage_effect_template(
            "Target creature you control deals damage equal to its power to another target creature.",
            card_name="Power Damage Fixture",
        )
        source = fixed_creature_power_damage_effect_template(
            "This creature deals damage equal to its power to any other target.",
            card_name="Power Damage Fixture",
            allow_source_pronoun=True,
        )
        self.assertIsNotNone(direct)
        self.assertIsNotNone(source)
        assert direct is not None and source is not None
        self.assertEqual(
            ["fighter"],
            direct.target_schema["groups"][1]["different_from_groups"],
        )
        self.assertTrue(source.target_schema["groups"][0]["source_exclusion"])


class FixedCreaturePowerDamageRuntimeTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.temporary = tempfile.TemporaryDirectory()
        database = Path(cls.temporary.name) / "fixed-creature-power-damage.sqlite3"
        runtime_fixture = Path(cls.temporary.name) / "creature-only-bite.json"
        runtime_fixture.write_text(
            json.dumps(
                {
                    "schema_version": 1,
                    "fixture_kind": "public_exact-list_card_data",
                    "source": "Runtime-only creature bite regression fixtures",
                    "cards": RUNTIME_CREATURE_ONLY_BITE_CARDS,
                },
                ensure_ascii=False,
                sort_keys=True,
            ),
            encoding="utf-8",
        )
        build_fixture_database(
            [
                ROOT / "tests" / "fixtures" / "scryfall-exact-lists.json",
                ROOT / "tests" / "fixtures" / "damage-replacement-cards.json",
                FIXTURE_PATH,
                runtime_fixture,
            ],
            database,
        )
        cls.db = CardDatabase(database)
        cls.mishra, cls.zimone = load_fixture_decks(cls.db)

    tearDownClass = native_database_teardown()

    def session(self, seed: int, *, card_name: str | None = None):
        mishra = copy.deepcopy(self.mishra)
        if card_name is not None:
            next(
                entry for entry in mishra.entries if entry.board == "mainboard"
            ).name = card_name
        session = make_session(
            self.db,
            mishra,
            copy.deepcopy(self.zimone),
            players=4,
            seed=seed,
            auto_pass_empty=False,
        )
        keep_all(session)
        return reset_rules_fixture_session(session)

    @staticmethod
    def named_card(engine, name: str):
        return next(
            card
            for card in engine.state.cards.values()
            if card.owner == "A"
            and card.printed_name == name
            and card.zone != "command"
        )

    def promote(self, engine, *names: str) -> None:
        records = tuple(self.db.lookup(name) for name in names)
        for record in records:
            for program in engine.semantics.programs_for_oracle(record.oracle_id):
                engine.semantics.remove(program.key)
        register_generated_programs(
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
        source = self.named_card(engine, name)
        engine.move_card(source.object_id, "hand", log=False)
        engine.state.players["A"].mana_pool.update(mana)
        set_phase_step(engine, 'A')
        engine.state.priority_player = "A"
        hints = engine._priority_action_hints("A")
        action = next(
            row for row in hints["actions"] if row.get("card") == source.ref
        )
        engine._issue_priority("A", hints)
        return source, action

    def add_permanent(self, engine, *, name: str, seat: str, ref: str):
        record = self.db.lookup(name)
        register_generated_programs(
            self.db,
            engine.semantics,
            (record,),
            trust_level="provisional",
            capability_registry=trusted_registry(),
            capability_profile=engine.state.config.review_profile,
            promote_exact_runtime_handlers=True,
            promote_exact_trigger_programs=True,
            promote_exact_capability_declarations=True,
        )
        card = make_battlefield_card_instance(
            engine, record, seat, ref, card_cls=CardInstance
        )
        engine.state.cards[card.object_id] = card
        engine.state.players[seat].zones["battlefield"].append(card.object_id)
        return card

    def resolve_all(self, session):
        for _ in range(96):
            decision = session.state.pending_decision
            if decision is not None and decision.kind != "priority":
                return decision
            if not session.state.stack:
                return None
            principal = session.pending_principals()[0]
            result = scenario.accepted_action(self, session.act, principal, {"action_id": "pass"})
        self.fail("Resolution did not stabilize")

    def assert_replays(self, session, label: str) -> None:
        assert_fixture_replays(self, session, self.db, label)

    def _entry_fight_game(self, seed, *, own="Grizzly Bears", rival="Grizzly Bears"):
        from common import DB_PATH

        # Use the job's selected catalog for these originals. Older combat cases use their local fixture.
        if "db" not in vars(self):
            self.db = self.enterContext(CardDatabase(DB_PATH))
            self.registry = load_default_capability_registry()
            commander = "Isamaru, Hound of Konda"
            self.deck = DeckDefinition("Entry fight", [
                DeckEntry(commander, 1, "commander"), DeckEntry("Plains", 30),
            ], [commander])
        game = InheritedNativeFixture.session(self, seed)
        game.state.config.semantic_policy = "trusted_only"
        source = self.add(game.engine, "T'Pring, Never Parted", zone="hand", ref="entrant")
        self.assertEqual("29775eb6-f658-4839-a434-2fa063069f1c", source.oracle_id)
        self.assert_closed(game, source)
        first = self.add(game.engine, own, ref="own") if own else None
        second = self.add(game.engine, rival, seat="B", ref="rival") if rival else None
        return game, source, first, second

    def _enter_fight(self, game, source, *, pair=None):
        for seat in "ABCD":
            game.state.players[seat].mana_pool.update({"C": 10, "G": 3, "U": 4, "B": 4, "W": 3, "R": 3})
        scenario.prepare_checkpoint(self, game)
        self.cast_for(game, "A", source)
        self.resolve_top(game)
        if pair:
            self.target(game, "A", [card.ref for card in pair])
            self.assertEqual([card.ref for card in pair], game.state.stack[-1].targets)

    @staticmethod
    def _fight_watches(game):
        from quorune.rules.watched_death_counter_draw import FIGHT_EVENT
        return [t for t in game.state.delayed_triggers if t.active and t.event_kind == FIGHT_EVENT]

    def _fight_choice(self, game, answer="apply", *, existing=0):
        from runtime_assertion_support import assert_rejected_action_preserves_state_hash

        decision = self.resolve_all(game)
        self.assertEqual(("semantic.choice", ["A"]), (decision.kind, decision.actors))
        self.assertEqual(existing, len(self._fight_watches(game)))
        command = {"action_id": "choose", "choice": answer}
        assert_rejected_action_preserves_state_hash(self, game, "pilot:B", command)
        assert_rejected_action_preserves_state_hash(self, game, "pilot:A", {**command, "choice": "both"})
        scenario.accepted_action(self, game.act, "pilot:A", command)

    def _order_fight_draws(self, game):
        from runtime_assertion_support import assert_rejected_action_preserves_state_hash

        self.assertEqual("trigger.order", game.state.pending_decision.kind)
        refs = [item.ref for batch in game.state.pending_trigger_batches for item in batch.items]
        self.assertEqual(2, len(refs))
        self.assertEqual(2, len(set(refs)))
        command = {"action_id": "order", "triggers": refs[::-1]}
        assert_rejected_action_preserves_state_hash(self, game, "pilot:C", command)
        assert_rejected_action_preserves_state_hash(self, game, "pilot:A", {**command, "triggers": refs[:1]})
        game = self.replay(game, load=True)
        scenario.accepted_action(self, game.act, "pilot:A", command)
        self.assertEqual(["A", "A"], [item.controller for item in game.state.stack])
        self.assertTrue(all(item.context.get("delayed_trigger_ref") for item in game.state.stack))
        return game

    def test_entry_fight_announces_both_required_creatures_and_excludes_source(self):
        from runtime_assertion_support import assert_rejected_action_preserves_state_hash

        game, source, own, other = self._entry_fight_game(701140901)
        shroud = self.add(game.engine, "Elvish Lookout", seat="C")
        self._enter_fight(game, source)
        self.assertEqual(("semantic.target", ["A"]), (game.state.pending_decision.kind, game.state.pending_decision.actors))
        for pair in ([], [own.ref], [source.ref, other.ref], [own.ref, own.ref], [other.ref, own.ref],
                     [own.ref, shroud.ref], [own.ref, "absent"]):
            assert_rejected_action_preserves_state_hash(self, game, "pilot:A", {"action_id": "choose", "targets": pair})
        self.target(game, "A", [own.ref, other.ref])
        self.assertEqual([own.ref, other.ref], game.state.stack[-1].targets)
        self._fight_choice(game, "decline")
        self.assertIsNone(self.resolve_all(game))
        self.assertFalse(self._fight_watches(game))
        self.replay(game)
        for index, (first, second) in enumerate(((None, "Grizzly Bears"), ("Grizzly Bears", None))):
            game, source, _, _ = self._entry_fight_game(701140902 + index, own=first, rival=second)
            self._enter_fight(game, source)
            self.assertIsNone(self.resolve_all(game))
            self.assertFalse(self._fight_watches(game))
            self.assertFalse(game.state.stack)

    def test_optional_entry_fight_revalidates_both_roles_and_can_decline(self):
        for index, mode in enumerate(("decline", "self-left", "blink", "both-left")):
            with self.subTest(mode=mode):
                game, source, own, other = self._entry_fight_game(701140910 + index, own="Giant Spider")
                response = self.add(game.engine, "Unsummon", zone="hand")
                blink = self.add(game.engine, "Cloudshift", seat="B", zone="hand")
                self._enter_fight(game, source, pair=(own, other))
                if mode in ("self-left", "both-left"):
                    self.cast_for(game, "A", response, [source.ref if mode == "self-left" else own.ref])
                    self.resolve_top(game)
                if mode in ("blink", "both-left"):
                    original = other.logical_object_id
                    self.cast_for(game, "B", blink, [other.ref])
                    self.resolve_top(game)
                    self.assertNotEqual(original, game.state.cards[other.object_id].logical_object_id)
                before_draws = len(game.state.players["A"].draw_history)
                pending = self.resolve_all(game)
                if mode == "both-left":
                    self.assertIsNone(pending)
                elif mode == "blink" and pending is None:
                    self.assertFalse(game.state.stack)
                else:
                    self._fight_choice(game, "decline" if mode == "decline" else "apply")
                self.assertIsNone(self.resolve_all(game))
                if mode == "self-left":
                    self.assertEqual("hand", game.state.cards[source.object_id].zone)
                    self.assertEqual(2, game.state.cards[own.object_id].marked_damage)
                    self.assertEqual("graveyard", game.state.cards[other.object_id].zone)
                    self.assertEqual(1, len(game.state.players["A"].draw_history) - before_draws)
                else:
                    self.assertFalse(self._fight_watches(game))
                    self.assertFalse(any(e.code == "effect.creature_power_damage" and any(e.details["dealt_amounts"])
                                         for e in game.state.events))
                self.replay(game)

    def test_accepted_entry_fight_pins_participants_despite_prevention(self):
        for index, (mode, first, second) in enumerate((
            ("zero", "Ornithopter", "Phyrexian Walker"),
            ("prevent", "Grizzly Bears", "Grizzly Bears"),
            ("deathtouch", "Typhoid Rats", "Wall of Wood"),
            ("pump", "Grizzly Bears", "Giant Spider"),
        )):
            with self.subTest(mode=mode):
                game, source, own, other = self._entry_fight_game(701140920 + index, own=first, rival=second)
                growth = self.add(game.engine, "Giant Growth", zone="hand")
                removal = self.add(game.engine, "Murder", seat="C", zone="hand")
                if mode == "prevent":
                    own.counters["shield"] = other.counters["shield"] = 1
                self._enter_fight(game, source, pair=(own, other))
                if mode == "pump":
                    self.cast_for(game, "A", growth, [own.ref])
                    self.resolve_top(game)
                draws = len(game.state.players["A"].draw_history)
                if mode == "zero":
                    self.assertEqual("semantic.choice", self.resolve_all(game).kind)
                    omitted = self.replay(game, load=True)
                    with patch("quorune.rules.watched_death_counter_draw.schedule_fight_watches") as missing:
                        self._fight_choice(omitted)
                        self.assertIsNone(self.resolve_all(omitted))
                        missing.assert_called_once()
                    self.assertEqual([], self._fight_watches(omitted))
                    self.cast_for(omitted, "C", removal, [other.ref])
                    self.assertIsNone(self.resolve_all(omitted))
                    self.assertEqual(draws, len(omitted.state.players["A"].draw_history))
                self._fight_choice(game)
                self.assertIsNone(self.resolve_all(game))
                if mode in {"zero", "prevent"}:
                    self.assertEqual(2, len(self._fight_watches(game)))
                    for card in (own, other):
                        live = game.state.cards[card.object_id]
                        self.assertEqual(("battlefield", 0, 0), (live.zone, live.marked_damage, live.counters.get("shield", 0)))
                    self.assertEqual(draws, len(game.state.players["A"].draw_history))
                    self.cast_for(game, "C", removal, [other.ref])
                    self.assertIsNone(self.resolve_all(game))
                else:
                    self.assertEqual(2 if mode == "pump" else 0, game.state.cards[own.object_id].marked_damage)
                self.assertEqual("graveyard", game.state.cards[other.object_id].zone)
                self.assertEqual(draws + 1, len(game.state.players["A"].draw_history))
                self.assertEqual(1, len(self._fight_watches(game)))
                self.replay(game)

    def test_fought_creatures_each_trigger_a_separate_same_turn_draw(self):
        game, source, own, other = self._entry_fight_game(701140930)
        bounce = self.add(game.engine, "Unsummon", seat="C", zone="hand")
        own.counters["charge"] = 2
        self._enter_fight(game, source, pair=(own, other))
        before = {seat: len(player.draw_history) for seat, player in game.state.players.items()}
        self._fight_choice(game)
        for card in (own, other):
            self.assertEqual("graveyard", game.state.cards[card.object_id].zone)
        game = self._order_fight_draws(game)
        self.assertFalse(self._fight_watches(game))
        self.cast_for(game, "C", bounce, [source.ref])
        self.resolve_top(game)
        self.assertEqual("hand", game.state.cards[source.object_id].zone)
        for n in (1, 2):
            self.assertEqual("priority", game.state.pending_decision.kind)
            self.resolve_top(game)
            self.assertEqual(before["A"] + n, len(game.state.players["A"].draw_history))
        self.assertFalse(game.state.stack)
        for seat in "BCD":
            self.assertEqual(before[seat], len(game.state.players[seat].draw_history))
        self.replay(game)

        # A second entry may establish a second watch for the same surviving pair.
        game, source, own, other = self._entry_fight_game(701140931, own="Ornithopter", rival="Darksteel Myr")
        blink = self.add(game.engine, "Cloudshift", zone="hand")
        disfigure = self.add(game.engine, "Disfigure", seat="B", zone="hand")
        self._enter_fight(game, source, pair=(own, other))
        self._fight_choice(game)
        self.cast_for(game, "A", blink, [source.ref])
        self.resolve_top(game)
        self.target(game, "A", [own.ref, other.ref])
        self._fight_choice(game, existing=2)
        watches = self._fight_watches(game)
        self.assertEqual(4, len(watches))
        self.assertEqual(2, len({row.source_logical_object_id for row in watches}))
        before = len(game.state.players["A"].draw_history)
        self.cast_for(game, "B", disfigure, [other.ref])
        self.resolve_top(game)
        game = self._order_fight_draws(game)
        self.assertIsNone(self.resolve_all(game))
        self.assertEqual(before + 2, len(game.state.players["A"].draw_history))
        self.assertEqual(2, len(self._fight_watches(game)))
        self.replay(game)

    def test_fight_death_watches_expire_and_ignore_new_objects(self):
        from runtime_assertion_support import advance_journey_until

        for index, mode in enumerate(("blink", "exile", "unrelated", "noncreature", "control", "next-turn", "departed")):
            with self.subTest(mode=mode):
                game, source, own, other = self._entry_fight_game(701140940 + index, own="Ornithopter", rival="Phyrexian Walker")
                unrelated = self.add(game.engine, "Grizzly Bears", seat="C")
                removal = self.add(game.engine, "Murder", seat="B", zone="hand")
                if mode in ("next-turn", "departed"):
                    for land in range(3):
                        self.add(game.engine, "Swamp", seat="B", ref=f"swamp-{land}")
                if mode == "control":
                    self.add(game.engine, "Vedalken Orrery", seat="B")
                response_name = {"blink": "Cloudshift", "exile": "Swords to Plowshares",
                                 "control": "Confiscate", "noncreature": "Swift Reconfiguration"}.get(mode)
                response = self.add(game.engine, response_name, seat="B", zone="hand") if response_name else None
                if mode == "noncreature":
                    removal = self.add(game.engine, "Disenchant", seat="B", zone="hand")
                self._enter_fight(game, source, pair=(own, other))
                self._fight_choice(game)
                self.assertEqual(2, len(self._fight_watches(game)))
                if response:
                    self.cast_for(game, "B", response, [source.ref if mode == "control" else other.ref])
                    self.assertIsNone(self.resolve_all(game))
                if mode == "control":
                    self.assertEqual("B", game.state.cards[source.object_id].controller)
                if mode == "noncreature":
                    self.assertNotIn("creature", game.engine._effective_type_parts(game.state.cards[other.object_id])[0])
                if mode == "next-turn":
                    turn = game.state.turn_sequence
                    advance_journey_until(self, game, lambda s: s.state.turn_sequence > turn
                                          and s.state.phase == "precombat_main", decision_principal="pilot:B")
                    self.assertFalse(self._fight_watches(game))
                if mode == "departed":
                    self.priority(game, "A")
                    scenario.accepted_action(self, game.act, "pilot:A",
                                             {"action_id": "concede", "choices": {"confirm_concede": True}})
                    self.assertNotIn("A", game.engine.active_seats)
                before = {seat: len(player.draw_history) for seat, player in game.state.players.items()}
                if mode == "exile":
                    self.assertEqual("exile", game.state.cards[other.object_id].zone)
                else:
                    victim = unrelated if mode == "unrelated" else other
                    self.cast_for(game, "B", removal, [victim.ref])
                    self.assertIsNone(self.resolve_all(game))
                    self.assertEqual("graveyard", game.state.cards[victim.object_id].zone)
                for seat in game.engine.active_seats:
                    self.assertEqual(before[seat] + int(mode == "control" and seat == "A"),
                                     len(game.state.players[seat].draw_history))
                self.replay(game)

    def test_fight_watch_requires_typed_source_and_replays_private_draws(self):
        from dataclasses import replace
        from quorune.card_programs.binding import bind_semantic_program_runtime
        from quorune.rules.creature_power_damage_capability_shapes import ENTRY_FIGHT_DRAW_CAPABILITY
        from quorune.rules.watched_death_counter_draw import capture_fight_watch
        from runtime_assertion_support import assert_rejected_action_preserves_state_hash

        game, source, own, other = self._entry_fight_game(701140950, rival="Ornithopter")
        for index in range(2):
            self.add(game.engine, "Furnace of Rath", ref=f"furnace-{index}")
        self.add(game.engine, "Teferi's Ageless Insight")
        exact = self.assert_shared_capability_required(source.oracle_id, ENTRY_FIGHT_DRAW_CAPABILITY)
        node, = exact.faces[0].nodes
        record = self.db.lookup(source.printed_name, fuzzy=False)
        self.assertEqual((0, len(record.oracle_text)), (node.span.start, node.span.end))
        program, = game.engine.semantics.programs_for_oracle(source.oracle_id)
        self.assertTrue(game.engine.semantic_program_is_current_trusted(program))
        swapped = copy.deepcopy(program.target_schema)
        swapped["groups"][0]["controller_relation"] = "opponent"
        for change in ({"event": "creature.attacks"}, {"target_schema": swapped},
                       {"effects": [{**program.effects[0], "inject_watch": True}]}):
            report = bind_semantic_program_runtime(replace(program, **change), capability_registry=self.registry,
                                                   profile="commander_review")
            self.assertFalse(report["strict"], change)
        self._enter_fight(game, source, pair=(own, other))
        pending = self.resolve_all(game)
        self.assertEqual("semantic.choice", pending.kind)
        before = authoritative_state_hash(game.state)
        with self.assertRaises(GameRuleError):
            capture_fight_watch(game.engine, {"_runtime_source": {"stack_ref": "forged"}}, "A", own, other)
        self.assertEqual(before, authoritative_state_hash(game.state))
        game = self.replay(game, load=True)
        self._fight_choice(game)
        self.assertEqual("replacement.order", game.state.pending_decision.kind)
        self.assertFalse(self._fight_watches(game))
        self.assertEqual(0, game.state.cards[other.object_id].marked_damage)
        game = self.replay(game, load=True)
        principal, = game.pending_principals()
        options = game.packet(principal, full=True)["decision"]["ctx"]["options"]
        self.assertEqual(2, len(options))
        assert_rejected_action_preserves_state_hash(self, game, principal,
                                                    {"action_id": "choose", "replacement": "unissued"})
        before = len(game.state.players["A"].draw_history)
        private = game.state.players["A"].zones["library"][-2:]
        scenario.accepted_action(self, game.act, principal, {"action_id": "choose", "replacement": options[0]["id"]})
        self.assertIsNone(self.resolve_all(game))
        self.assertEqual(1, len(self._fight_watches(game)))
        self.assertEqual(before + 2, len(game.state.players["A"].draw_history))
        self.assertTrue(set(private) <= set(game.state.players["A"].zones["hand"]))
        for seat in ("pilot:B", "pilot:C", "pilot:D", "spectator"):
            packet = json.dumps(game.packet(seat, full=True))
            for oid in private:
                self.assertNotIn(oid, packet)
        self.replay(game)

    def test_entry_fight_rejects_a_teammate_and_rechecks_control(self):
        from quorune.rules.variant_spec import Variant, VariantSpec
        from runtime_assertion_support import assert_rejected_action_preserves_state_hash

        game, source, first, _ = self._entry_fight_game(70114961, rival=None)
        ally = self.add(game.engine, "Grizzly Bears", seat="B", ref="ally")
        rival = self.add(game.engine, "Grizzly Bears", seat="C", ref="rival")
        other = self.add(game.engine, "Grizzly Bears", seat="D", ref="other-rival")
        order = tuple(game.state.turn_order)
        self.assertEqual(("A", "B", "C", "D"), order)
        variant = VariantSpec.resolve(Variant.TEAM_VS_TEAM, order,
                                      teams=("blue", "blue", "red", "red"))
        game.state.config.multiplayer = variant
        game.state.influence_snapshot = variant.turn_start(order).influence
        self._enter_fight(game, source)
        packet = game.packet("pilot:A", full=True)["decision"]
        own_group, opposing_group = packet["ctx"]["target_schema"]["groups"]
        self.assertIn(first.ref, own_group["legal_refs"])
        self.assertNotIn(source.ref, own_group["legal_refs"])
        self.assertNotIn(ally.ref, own_group["legal_refs"])
        self.assertIn(rival.ref, opposing_group["legal_refs"])
        self.assertIn(other.ref, opposing_group["legal_refs"])
        self.assertNotIn(first.ref, opposing_group["legal_refs"])
        self.assertNotIn(ally.ref, opposing_group["legal_refs"])
        for pair in ([first.ref, ally.ref], [ally.ref, rival.ref]):
            assert_rejected_action_preserves_state_hash(
                self, game, "pilot:A", {"action_id": "choose", "targets": pair},
            )
        self.target(game, "A", [first.ref, rival.ref])
        self._fight_choice(game, "decline")
        self.assertIsNone(self.resolve_all(game))
        self.assertFalse(self._fight_watches(game))
        self.replay(game)

        # The same two live objects can cease to satisfy their controller roles.
        game, source, first, rival = self._entry_fight_game(70114962)
        self.add(game.engine, "Vedalken Orrery", seat="B")
        steal = self.add(game.engine, "Confiscate", seat="B", zone="hand")
        self._enter_fight(game, source, pair=(first, rival))
        self.cast_for(game, "B", steal, [first.ref])
        self.resolve_top(game)
        self.assertEqual("B", game.state.cards[first.object_id].controller)
        decision = self.resolve_all(game)
        if decision is not None:
            self._fight_choice(game)
        self.assertIsNone(self.resolve_all(game))
        self.assertFalse(self._fight_watches(game))
        for card in (first, rival):
            current = game.state.cards[card.object_id]
            self.assertEqual(("battlefield", 0), (current.zone, current.marked_damage))
        self.replay(game)

    def test_two_distinct_fight_sources_draw_in_apnap_order_and_keep_private_refs(self):
        from runtime_assertion_support import assert_rejected_action_preserves_state_hash

        game, left, first, rival = self._entry_fight_game(70114963, own="Ornithopter", rival="Phyrexian Walker")
        right = self.add(game.engine, "T'Pring, Never Parted", seat="B", zone="hand", ref="second-entrant")
        self.add(game.engine, "Vedalken Orrery", seat="B")
        removal = self.add(game.engine, "Murder", seat="C", zone="hand")
        self._enter_fight(game, left, pair=(first, rival))
        self._fight_choice(game)
        self.assertIsNone(self.resolve_all(game))
        self.assertEqual(2, len(self._fight_watches(game)))
        self.cast_for(game, "B", right)
        self.resolve_top(game)
        self.target(game, "B", [rival.ref, first.ref])
        decision = self.resolve_all(game)
        self.assertEqual(("semantic.choice", ["B"]), (decision.kind, decision.actors))
        apply = {"action_id": "choose", "choice": "apply"}
        assert_rejected_action_preserves_state_hash(self, game, "pilot:A", apply)
        scenario.accepted_action(self, game.act, "pilot:B", apply)
        self.assertIsNone(self.resolve_all(game))
        watches = self._fight_watches(game)
        self.assertEqual(4, len({w.ref for w in watches}))
        self.assertCountEqual([(w.controller, w.source_object_id) for w in watches],
                              [("A", left.object_id)] * 2 + [("B", right.object_id)] * 2)
        before = {s: len(game.state.players[s].draw_history) for s in "ABCD"}
        top = {s: game.state.players[s].zones["library"][-1] for s in "AB"}
        for oid in top.values():
            ref = game.state.cards[oid].ref
            for viewer in ("pilot:A", "pilot:B", "pilot:C", "pilot:D", "spectator"):
                self.assertNotIn(ref, json.dumps(game.packet(viewer, full=True)))
        self.cast_for(game, "C", removal, [first.ref])
        self.resolve_top(game)
        self.assertEqual("graveyard", game.state.cards[first.object_id].zone)
        self.assertEqual([("A", left.object_id), ("B", right.object_id)],
                         [(item.controller, item.source_object_id) for item in game.state.stack])
        self.assertTrue(all(item.context.get("delayed_trigger_ref") for item in game.state.stack))
        self.assertEqual(2, len(self._fight_watches(game)))
        game = self.replay(game, load=True)
        for drawer in ("B", "A"):
            self.assertEqual(drawer, game.state.stack[-1].controller)
            self.resolve_top(game)
            before[drawer] += 1
            self.assertEqual(before, {s: len(game.state.players[s].draw_history) for s in "ABCD"})
            oid = top[drawer]
            self.assertIn(oid, game.state.players[drawer].zones["hand"])
            ref = game.state.cards[oid].ref
            self.assertIn(ref, json.dumps(game.packet("pilot:" + drawer, full=True)))
            for viewer in ("pilot:A", "pilot:B", "pilot:C", "pilot:D", "spectator"):
                if viewer != "pilot:" + drawer:
                    packet = json.dumps(game.packet(viewer, full=True))
                    self.assertNotIn(oid, packet)
                    self.assertNotIn(ref, packet)
        self.assertFalse(game.state.stack)
        self.replay(game)

    def test_fight_watch_denies_integer_substitution_for_required_creature(self):
        from dataclasses import replace

        from quorune.card_programs.binding import bind_semantic_program_runtime
        from quorune.rules.creature_power_damage_capability_shapes import entry_fight_draw_program_dependencies

        game, source, _, _ = self._entry_fight_game(70114964)
        program, = game.engine.semantics.programs_for_oracle(source.oracle_id)
        self.assertTrue(game.engine.semantic_program_is_current_trusted(program))
        self.assertEqual("opposing_controller", program.target_schema["groups"][1]["controller_relation"])
        altered = copy.deepcopy(program.target_schema)
        altered["groups"][1]["controller_relation"] = "opponent"
        different_controller = replace(program, target_schema=altered)
        with self.assertRaises(ValueError):
            entry_fight_draw_program_dependencies(different_controller)
        self.assertFalse(bind_semantic_program_runtime(
            different_controller, capability_registry=self.registry, profile="commander_review",
        )["strict"])
        changed = copy.deepcopy(program.effects)
        changed[0]["effects"][0]["target_must_be_creature"] = 1
        invalid = replace(program, effects=changed)
        with self.assertRaises(ValueError):
            entry_fight_draw_program_dependencies(invalid)
        report = bind_semantic_program_runtime(invalid, capability_registry=self.registry, profile="commander_review")
        self.assertFalse(report["strict"])
        self.assertTrue(report["blockers"])

    def test_fight_loses_the_opposing_target_if_a_teammate_takes_control(self):
        from quorune.rules.variant_spec import Variant, VariantSpec

        game, source, first, _ = self._entry_fight_game(70114965, rival=None)
        rival = self.add(game.engine, "Grizzly Bears", seat="C", ref="rival")
        self.add(game.engine, "Vedalken Orrery", seat="B")
        steal = self.add(game.engine, "Confiscate", seat="B", zone="hand")
        order = tuple(game.state.turn_order)
        self.assertEqual(("A", "B", "C", "D"), order)
        spec = VariantSpec.resolve(Variant.TEAM_VS_TEAM, order, teams=("blue", "blue", "red", "red"))
        game.state.config.multiplayer = spec
        game.state.influence_snapshot = spec.turn_start(order).influence
        self._enter_fight(game, source, pair=(first, rival))
        self.cast_for(game, "B", steal, [rival.ref])
        self.resolve_top(game)
        self.assertEqual("B", game.state.cards[rival.object_id].controller)
        if self.resolve_all(game) is not None:
            self._fight_choice(game)
        self.assertIsNone(self.resolve_all(game))
        self.assertFalse(self._fight_watches(game))
        for card in (first, rival):
            current = game.state.cards[card.object_id]
            self.assertEqual(("battlefield", 0), (current.zone, current.marked_damage))
        self.replay(game)

    def test_source_death_trigger_captures_power_and_damage_lki(self):
        session = self.session(40208, card_name="Death Archer")
        engine = session.engine
        self.promote(engine, "Death Archer")
        source = self.named_card(engine, "Death Archer")
        target = self.creature(engine, "B")
        engine.move_card(
            source.object_id,
            "battlefield",
            controller="A",
            semantic_events=False,
            log=False,
        )
        engine.move_card(
            target.object_id,
            "battlefield",
            controller="B",
            semantic_events=False,
            log=False,
        )
        source.annotations["continuous_power"] = 4
        target.annotations["continuous_toughness"] = 20
        program = next(
            candidate
            for candidate in engine.semantics.programs_for_oracle(source.oracle_id)
            if candidate.event == "creature.dies.self"
        )
        old_identity = source.logical_object_id
        engine.move_card(
            source.object_id,
            "graveyard",
            reason="creature-power LKI trigger witness",
            semantic_events=True,
        )
        engine._stabilize()
        item = next(
            value
            for value in engine.state.stack
            if value.semantic_key == program.key
        )
        from quorune.scalar_effect_amount_model import SCALAR_REFERENCE_CONTEXT
        from quorune.rules.stack_damage_sources import SOURCE_DAMAGE_CONTEXT
        snapshot = item.context[SCALAR_REFERENCE_CONTEXT]['source']
        self.assertEqual(4, snapshot["power"])
        self.assertEqual(old_identity, snapshot["logical_object_id"])
        self.assertEqual(old_identity, item.context[SOURCE_DAMAGE_CONTEXT]['logical_object_id'])
        self.assertEqual("semantic.target", engine.state.pending_decision.kind)
        reset_session_checkpoint_and_logs(session, engine.state, checkpoint_envelope)
        chosen = scenario.accepted_action(self, session.act,
            "pilot:A",
            {"action_id": "choose", "targets": [target.ref]},
        )
        self.assertIsNone(self.resolve_all(session))
        self.assertEqual("graveyard", source.zone)
        self.assertEqual(4, target.marked_damage)
        self.assert_replays(session, "creature-power-death-trigger")

    def test_prepared_fight_resolves_in_printed_order(self):
        session = self.session(40207, card_name="Prepared Fight")
        engine = session.engine
        self.promote(engine, "Prepared Fight")
        fighter, opponent = self.stage_creatures(
            session,
            source_power=2,
            target_power=1,
        )
        _spell, action = self.ready_spell(
            session,
            "Prepared Fight",
            {"C": 2, "G": 1},
        )
        cast = scenario.accepted_action(self, session.act,
            "pilot:A",
            {
                "action_id": action["id"],
                "targets": [fighter.ref, opponent.ref],
                "pay": "manual",
                "payment": {"C": 2, "G": 1},
            },
        )
        self.assertIsNone(self.resolve_all(session))
        self.assertEqual(1, fighter.counters["+1/+1"])
        self.assertEqual(1, fighter.marked_damage)
        self.assertEqual(3, opponent.marked_damage)

    @staticmethod
    def creature(engine, seat: str, *, exclude=()):
        excluded = set(exclude)
        for card in engine.state.cards.values():
            if (
                card.owner == seat
                and card.object_id not in excluded
                and card.zone != "command"
                and card.is_card_object
                and "creature"
                in engine._type_parts(
                    str(engine._effective_card_data(card).get("type_line") or "")
                )[0]
            ):
                return card
        raise AssertionError("No creature fixture is available")

    def stage_creatures(self, session, *, source_power: int, target_power: int):
        engine = session.engine
        source = self.creature(engine, "A")
        target = self.creature(engine, "B")
        engine.move_card(source.object_id, "battlefield", controller="A", log=False)
        engine.move_card(target.object_id, "battlefield", controller="B", log=False)
        source.annotations.update(
            {"continuous_power": source_power, "continuous_toughness": 20}
        )
        target.annotations.update(
            {"continuous_power": target_power, "continuous_toughness": 20}
        )
        source.marked_damage = 0
        target.marked_damage = 0
        return source, target

    @staticmethod
    def effect(kind: str, source: str, target: str, *, lki=None):
        return {
            "op": CREATURE_POWER_DAMAGE_OPERATION,
            "kind": kind,
            "source": source,
            "target": target,
            "target_must_be_creature": kind == "fight",
            "source_lki": lki,
        }

    def test_compiler_capability_runtime_descriptor_matrix_is_consistent(self):
        cases = (
            (
                "Target creature you control fights target creature an "
                "opponent controls.",
                "fight",
                True,
                (3, 2),
            ),
            (
                "Target creature you control deals damage equal to its power "
                "to target creature an opponent controls.",
                "bite",
                True,
                (3,),
            ),
            (
                "Target creature you control deals damage equal to its power "
                "to any target.",
                "bite",
                False,
                (3,),
            ),
        )
        for index, (text, kind, creature_only, expected) in enumerate(cases):
            with self.subTest(kind=kind, creature_only=creature_only):
                session = self.session(40_200 + index)
                engine = session.engine
                source, target = self.stage_creatures(
                    session,
                    source_power=3,
                    target_power=2,
                )
                template = fixed_creature_power_damage_effect_template(
                    text,
                    card_name="Power Damage Fixture",
                )
                self.assertIsNotNone(template)
                assert template is not None
                self.assertIn(
                    CREATURE_POWER_DAMAGE_CAPABILITY,
                    fixed_creature_power_damage_node_capabilities(
                        effects=template.effects,
                        target_schema=template.target_schema,
                        mechanic_ids=template.mechanics,
                    ),
                )
                effect = {
                    **template.effects[-1],
                    "source": source.ref,
                    "target": target.ref if creature_only else "B",
                }
                life_before = engine.state.players["B"].life

                dealt = engine.apply_effect(effect, actor="A")

                self.assertEqual(expected, dealt)
                if creature_only:
                    self.assertEqual(3, target.marked_damage)
                else:
                    self.assertEqual(
                        life_before - 3,
                        engine.state.players["B"].life,
                    )

    def test_fight_and_bite_resolve_through_canonical_damage(self):
        session = self.session(40200)
        engine = session.engine
        source, target = self.stage_creatures(
            session,
            source_power=3,
            target_power=2,
        )

        dealt = engine.apply_effect(
            self.effect("fight", source.ref, target.ref),
            actor="A",
        )
        self.assertEqual((3, 2), dealt)
        self.assertEqual(2, source.marked_damage)
        self.assertEqual(3, target.marked_damage)

        source.marked_damage = 0
        target.marked_damage = 0
        dealt = engine.apply_effect(
            self.effect("bite", source.ref, target.ref),
            actor="A",
        )
        self.assertEqual((3,), dealt)
        self.assertEqual(0, source.marked_damage)
        self.assertEqual(3, target.marked_damage)

    def test_targeted_source_creature_only_bite_compiles_and_executes(self):
        session = self.session(40_210, card_name="Targeted Creature Bite")
        engine = session.engine
        self.promote(engine, "Targeted Creature Bite")
        source, target = self.stage_creatures(
            session,
            source_power=4,
            target_power=2,
        )
        spell, action = self.ready_spell(
            session,
            "Targeted Creature Bite",
            {"C": 1, "G": 1},
        )
        reset_session_checkpoint_and_logs(session, engine.state, checkpoint_envelope)

        cast = scenario.accepted_action(self, session.act,
            "pilot:A",
            {
                "action_id": action["id"],
                "targets": [source.ref, target.ref],
                "pay": "manual",
                "payment": {"C": 1, "G": 1},
            },
        )
        self.assertIsNone(self.resolve_all(session))
        self.assertEqual(4, target.marked_damage)
        self.assertEqual(0, source.marked_damage)
        self.assertEqual("graveyard", spell.zone)
        self.assert_replays(session, "targeted-creature-only-bite")

    def test_source_self_creature_only_bite_compiles_and_executes(self):
        session = self.session(40_211, card_name="Source Creature Bite")
        engine = session.engine
        self.promote(engine, "Source Creature Bite")
        source = self.named_card(engine, "Source Creature Bite")
        target = self.creature(engine, "B")
        engine.move_card(source.object_id, "battlefield", controller="A", log=False)
        engine.move_card(target.object_id, "battlefield", controller="B", log=False)
        source.annotations.update(
            {"continuous_power": 3, "continuous_toughness": 20}
        )
        target.annotations["continuous_toughness"] = 20
        engine.state.players["A"].turns_begun = 1
        source.acquired_control_turn_count = 0
        set_phase_step(engine, 'A')
        engine.state.priority_player = "A"
        hints = engine._priority_action_hints("A")
        action = next(
            row
            for row in hints["actions"]
            if row.get("source") == source.ref
            and str(row.get("id") or "").startswith("activate:")
        )
        engine._issue_priority("A", hints)
        reset_session_checkpoint_and_logs(session, engine.state, checkpoint_envelope)

        activated = scenario.accepted_action(self, session.act,
            "pilot:A",
            {"action_id": action["id"], "targets": [target.ref]},
        )
        self.assertTrue(source.tapped)
        self.assertIsNone(self.resolve_all(session))
        self.assertEqual(3, target.marked_damage)
        self.assertEqual(0, source.marked_damage)
        self.assert_replays(session, "source-creature-only-bite")

    def test_fight_requires_both_current_creatures_and_bite_revalidates_targets(self):
        session = self.session(40201)
        engine = session.engine
        source, target = self.stage_creatures(
            session,
            source_power=4,
            target_power=2,
        )
        lki = capture_creature_power_damage_source_lki(
            engine,
            source,
            (self.effect("bite", "$source", target.ref),),
        )
        self.assertIsNotNone(lki)
        engine.move_card(source.object_id, "graveyard", log=False)

        self.assertEqual(
            (),
            engine.apply_effect(
                self.effect("fight", source.ref, target.ref, lki=lki),
                actor="A",
            ),
        )
        self.assertEqual(0, target.marked_damage)
        self.assertEqual(
            (4,),
            engine.apply_effect(
                self.effect("bite", source.ref, target.ref, lki=lki),
                actor="A",
            ),
        )
        self.assertEqual(4, target.marked_damage)

        target.marked_damage = 0
        engine.move_card(source.object_id, "battlefield", controller="A", log=False)
        source.annotations["continuous_power"] = 8
        self.assertEqual(
            (4,),
            engine.apply_effect(
                self.effect("bite", source.ref, target.ref, lki=lki),
                actor="A",
            ),
        )
        self.assertEqual(4, target.marked_damage)
        target.marked_damage = 0
        self.assertEqual(
            (),
            engine.apply_effect(
                self.effect("fight", source.ref, target.ref, lki=lki),
                actor="A",
            ),
        )

        engine.move_card(target.object_id, "graveyard", log=False)
        self.assertEqual(
            (),
            engine.apply_effect(
                self.effect("bite", source.ref, target.ref, lki=lki),
                actor="A",
            ),
        )
        self.assertEqual(0, target.marked_damage)

    def test_self_fight_and_malformed_effects_are_atomic(self):
        session = self.session(40202)
        engine = session.engine
        source, _target = self.stage_creatures(
            session,
            source_power=3,
            target_power=2,
        )
        dealt = engine.apply_effect(
            self.effect("fight", source.ref, source.ref),
            actor="A",
        )
        self.assertEqual((6,), dealt)
        self.assertEqual(6, source.marked_damage)

        for mutation in (
            {**self.effect("fight", source.ref, source.ref), "kind": "duel"},
            {**self.effect("fight", source.ref, source.ref), "unknown": True},
            {**self.effect("fight", source.ref, source.ref), "target_must_be_creature": False},
            {
                **self.effect("bite", source.ref, source.ref),
                "target_must_be_creature": "true",
            },
        ):
            with self.subTest(mutation=mutation):
                before = authoritative_state_hash(engine.state)
                with self.assertRaisesRegex(GameRuleError, "Creature-power"):
                    engine.apply_effect(mutation, actor="A")
                self.assertEqual(before, authoritative_state_hash(engine.state))

    def test_creature_power_damage_offer_commit_and_source_incarnations_are_exact(self):
        session = self.session(40203, card_name="Sacrifice Archer")
        engine = session.engine
        self.promote(engine, "Sacrifice Archer")
        source = self.named_card(engine, "Sacrifice Archer")
        engine.move_card(source.object_id, "battlefield", controller="A", log=False)
        engine.state.players["A"].turns_begun = 1
        source.acquired_control_turn_count = 0
        set_phase_step(engine, 'A')
        engine.state.priority_player = "A"
        hints = engine._priority_action_hints("A")
        action = next(
            row
            for row in hints["actions"]
            if row.get("source") == source.ref
            and str(row.get("id") or "").startswith("activate:")
        )
        engine._issue_priority("A", hints)
        reset_session_checkpoint_and_logs(session, engine.state, checkpoint_envelope)
        life_before = engine.state.players["B"].life
        result = scenario.accepted_action(self, session.act,
            "pilot:A",
            {"action_id": action["id"], "targets": ["B"]},
        )
        self.assertEqual("graveyard", source.zone)
        self.assertIn(
            CREATURE_POWER_DAMAGE_LKI_CONTEXT,
            engine.state.stack[-1].context,
        )
        self.assertIsNone(self.resolve_all(session))
        self.assertEqual(life_before - 3, engine.state.players["B"].life)
        self.assert_replays(session, "creature-power-sacrifice-activation")

    def test_creature_power_damage_four_player_projection_and_replay(self):
        session = self.session(40204, card_name="Fixed Bite")
        engine = session.engine
        self.promote(engine, "Fixed Bite")
        fighter = self.creature(engine, "A")
        engine.move_card(fighter.object_id, "battlefield", controller="A", log=False)
        fighter.annotations.update(
            {"continuous_power": 3, "continuous_toughness": 20}
        )
        spell, action = self.ready_spell(
            session,
            "Fixed Bite",
            {"C": 1, "R": 1},
        )
        reset_session_checkpoint_and_logs(session, engine.state, checkpoint_envelope)
        life_before = engine.state.players["B"].life
        result = scenario.accepted_action(self, session.act,
            "pilot:A",
            {
                "action_id": action["id"],
                "targets": [fighter.ref, "B"],
                "pay": "manual",
                "payment": {"C": 1, "R": 1},
            },
        )
        self.assertIsNone(self.resolve_all(session))
        self.assertEqual(life_before - 3, engine.state.players["B"].life)
        self.assertEqual("graveyard", spell.zone)
        for seat in engine.seats:
            rendered = json.dumps(session.packet(f"pilot:{seat}", full=True))
            self.assertIn(fighter.ref, rendered)
            self.assertNotIn(fighter.object_id, rendered)
            self.assertNotIn(fighter.logical_object_id, rendered)
        self.assert_replays(session, "creature-power-four-player")

    def test_creature_power_damage_composes_with_lki_prevention_replacement_and_results(self):
        session = self.session(40205)
        engine = session.engine
        source, _target = self.stage_creatures(
            session,
            source_power=3,
            target_power=2,
        )
        source.temporary_keywords.append("Lifelink")
        engine.semantics.put(
            SemanticProgram(
                key="test:creature-power-quantity",
                label="Double creature-power damage",
                oracle_id=source.oracle_id,
                ability_id="static:creature-power-quantity",
                active_zone="battlefield",
                event="damage",
                handlers=[quantity_descriptor(multiplier=2)],
                trust_level="provisional",
            )
        )
        source_life = engine.state.players["A"].life
        target_life = engine.state.players["B"].life
        with patch.object(
            type(engine),
            "semantic_program_is_current_trusted",
            return_value=True,
        ):
            replaced = engine.apply_effect(
                self.effect("bite", source.ref, "B"),
                actor="A",
            )
        self.assertEqual((6,), replaced)
        self.assertEqual(target_life - 6, engine.state.players["B"].life)
        self.assertEqual(source_life + 6, engine.state.players["A"].life)
        engine.semantics.remove("test:creature-power-quantity")
        engine.state.players["A"].life = source_life
        engine.state.players["B"].life = target_life
        shield = DamagePreventionShield(
            shield_id="creature-power-shield",
            source_id="effect:creature-power-shield",
            controller="B",
            subject=DamageSubject(ref="B", kind="player", controller="B"),
            mode=PreventionMode.AMOUNT,
            remaining=2,
            duration=DamageModifierDuration.UNTIL_END_OF_TURN,
            created_turn_sequence=engine.state.turn_sequence,
            damage_kind=PreventionDamageKind.ANY,
            recipient_kind=PreventionRecipientKind.ANY,
            scope=DamagePreventionScope(),
            label="Creature-power prevention",
        )
        engine.state.damage_prevention_shields.append(shield)
        prevented = engine.apply_effect(
            self.effect("bite", source.ref, "B"),
            actor="A",
        )
        self.assertEqual((1,), prevented)
        self.assertEqual(target_life - 1, engine.state.players["B"].life)
        self.assertEqual(source_life + 1, engine.state.players["A"].life)
        self.assertEqual([], engine.state.damage_prevention_shields)

    def test_polukranos_replacement_residuals_withhold_exact_fight_at_runtime(self):
        session = self.session(40209, card_name="Polukranos, Unchained")
        engine = session.engine
        self.promote(engine, "Polukranos, Unchained")
        source = self.named_card(engine, "Polukranos, Unchained")
        compiled = compile_oracle_card(
            self.db.lookup("Polukranos, Unchained"),
            capability_registry=trusted_registry(),
            capability_profile="commander_review",
        )
        self.assertEqual("partial", compiled.status)
        self.assertTrue(
            any(
                node.exact and CREATURE_POWER_DAMAGE_MECHANIC in node.mechanics
                for face in compiled.faces
                for node in face.nodes
            )
        )
        engine.move_card(source.object_id, "battlefield", controller="A", log=False)
        source.counters["+1/+1"] = 6
        engine.state.players["A"].turns_begun = 1
        source.acquired_control_turn_count = 0
        engine.state.config.semantic_policy = "trusted_only"
        set_phase_step(engine, 'A')
        engine.permissions.invalidate_current()
        engine.state.pending_decision = None
        engine._grant_priority("A")
        engine._issue_priority("A")
        legal = session.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]
        self.assertFalse(
            any(action.get("source") == source.ref for action in legal["actions"])
        )

    def test_creature_power_damage_replacement_choice_save_load_and_replay(self):
        session = self.session(40206, card_name="Fixed Bite")
        engine = session.engine
        self.promote(engine, "Fixed Bite")
        fighter = self.creature(engine, "A")
        engine.move_card(fighter.object_id, "battlefield", controller="A", log=False)
        fighter.annotations.update(
            {"continuous_power": 3, "continuous_toughness": 20}
       
        )
        self.add_permanent(
            engine,
            name="Furnace of Rath",
            seat="A",
            ref="A-FURNACE-ONE",
        )
        self.add_permanent(
            engine,
            name="Furnace of Rath",
            seat="A",
            ref="A-FURNACE-TWO",
        )
        _spell, action = self.ready_spell(
            session,
            "Fixed Bite",
            {"C": 1, "R": 1},
        )
        reset_session_checkpoint_and_logs(session, engine.state, checkpoint_envelope)
        life_before = engine.state.players["B"].life
        cast = scenario.accepted_action(self, session.act,
            "pilot:A",
            {
                "action_id": action["id"],
                "targets": [fighter.ref, "B"],
                "pay": "manual",
                "payment": {"C": 1, "R": 1},
            },
        )
        decision = self.resolve_all(session)
        self.assertIsNotNone(decision)
        assert decision is not None
        self.assertEqual("replacement.order", decision.kind)
        self.assertEqual(life_before, engine.state.players["B"].life)
        with tempfile.TemporaryDirectory() as temporary:
            record_dir = Path(temporary) / "creature-power-replacement"
            session.save(record_dir)
            loaded = CommanderSession.load(self.db, record_dir)
            packet = loaded.packet("pilot:B", full=True)
            options = packet["decision"]["ctx"]["options"]
            self.assertEqual(2, len(options))
            selected = options[0]["id"]
            choice = scenario.accepted_action(self, loaded.act,
                "pilot:B",
                {
                    "action_id": "choose",
                    "choices": {"replacement": selected},
                },
            )
            self.assertIsNone(self.resolve_all(loaded))
            self.assertEqual(
                life_before - 12,
                loaded.state.players["B"].life,
            )
            loaded.save(record_dir)
            replay = replay_record(record_dir, self.db, verify=True)
        self.assertTrue(replay["ok"], replay)

class OccurrencePowerDamageNativeTests(InheritedNativeFixture, unittest.TestCase):
    setUpClass = native_fixture.bound_native_database_setup(
        filename='occurrence-power.sqlite3',
        sources=(
            'bound-effect-program-cards.json',
            'prepared-power-damage-cards.json',
            'fixed-creature-power-damage-cards.json',
        ),
        deck_name='Occurrence power',
    )

    def cast_entrant(self, session, creature):
        self.cast(session, "A", creature)
        self.resolve_top(session)
        self.until(session, lambda game: game.state.pending_decision.kind == "semantic.target")
        self.assertEqual(["pilot:A"], session.pending_principals())

    def test_gleeful_arsonist_deals_current_or_departure_power_only_to_the_caster(self):
        for blink in (False, True):
            with self.subTest(blink=blink):
                session = self.session(120822041 + blink)
                source = self.add(session.engine, "Gleeful Arsonist")
                bear = self.add(session.engine, "Grizzly Bears", seat="B")
                unsummon = self.add(session.engine, "Unsummon", seat="B", zone="hand")
                growth = self.add(session.engine, "Giant Growth", zone="hand")
                cloudshift = self.add(session.engine, "Cloudshift", zone="hand")
                self.assert_closed(session, source)
                self.prepare(session, mana={"G": 1, "W": 1})
                session.state.players["B"].mana_pool["U"] = 1
                self.checkpoint(session)
                life = {seat: session.state.players[seat].life for seat in "ABCD"}
                original = source.logical_object_id

                self.cast_for(session, "B", unsummon, [bear.ref])
                self.assertEqual(1, self.trigger_count(session, source))
                trigger = session.state.stack[-1]
                self.assertEqual("B", trigger.context["player"])
                self.assertFalse(trigger.targets)

                self.cast_for(session, "A", growth, [source.ref])
                self.resolve_top(session)
                self.assertEqual(1, self.trigger_count(session, source))
                self.assertEqual(4, session.engine._numeric_stat(source.object_id, "power"))
                if blink:
                    self.cast_for(session, "A", cloudshift, [source.ref])
                    self.resolve_top(session)
                    returned = session.state.cards[source.object_id]
                    self.assertNotEqual(original, returned.logical_object_id)
                    self.assertEqual(1, session.engine._numeric_stat(returned.object_id, "power"))
                    pending = next(item for item in session.state.stack if item.ref == trigger.ref)
                    self.assertEqual(4, pending.context[CREATURE_POWER_DAMAGE_LKI_CONTEXT]["power"])

                session = self.replay(session, load=True)
                self.assertIsNone(self.resolve(session))
                life["B"] -= 4
                self.assertEqual(life, {seat: session.state.players[seat].life for seat in "ABCD"})
                self.replay(session, load=True)

    def test_justice_strike_uses_the_original_creatures_current_power_and_lifelink(self):
        for blink in (False, True):
            with self.subTest(blink=blink):
                session = self.session(120822020 + blink)
                strike = self.add(session.engine, "Justice Strike", zone="hand")
                creature = self.add(session.engine, "Vampire Nighthawk", seat="B")
                response = self.add(session.engine, "Cloudshift" if blink else "Giant Growth", seat="B", zone="hand")
                self.assert_closed(session, strike)
                self.assert_closed(session, creature)
                self.assert_closed(session, response)
                self.prepare(session, mana={"R": 1, "W": 1})
                session.state.players["B"].mana_pool.update({"W" if blink else "G": 1})
                self.checkpoint(session)
                life_before = {seat: session.state.players[seat].life for seat in "ABCD"}
                original = creature.logical_object_id
                offered = self.action(session, "A", strike)
                command = {"action_id": offered["id"], "targets": [creature.ref], "pay": "auto"}
                before = authoritative_state_hash(session.state)
                self.assertFalse(session.act("pilot:C", command).ok)
                self.assertFalse(session.act("pilot:A", {**command, "targets": [creature.ref, creature.ref]}).ok)
                self.assertEqual(before, authoritative_state_hash(session.state))
                result = scenario.accepted_action(self, session.act, "pilot:A", command)
                self.cast_for(session, "B", response, [creature.ref])
                self.resolve_top(session)
                current = session.state.cards[creature.object_id]
                if blink:
                    self.assertNotEqual(original, current.logical_object_id)
                else:
                    self.assertEqual(5, session.engine._numeric_stat(creature.object_id, "power"))
                self.assertIsNone(self.resolve(session))
                self.assertEqual("graveyard", session.state.cards[strike.object_id].zone)
                self.assertEqual("battlefield" if blink else "graveyard", session.state.cards[creature.object_id].zone)
                if not blink:
                    life_before["B"] += 5
                self.assertEqual(life_before, {seat: session.state.players[seat].life for seat in "ABCD"})
                self.replay(session, load=True)

    def test_warstorm_uses_later_power_and_the_original_damage_source_after_blink(self):
        for blink in (False, True):
            with self.subTest(blink=blink):
                session = self.session(120822001 + blink)
                watcher = self.add(session.engine, "Warstorm Surge")
                creature = self.add(session.engine, "Child of Night", zone="hand")
                growth = self.add(session.engine, "Giant Growth", zone="hand")
                response = self.add(session.engine, "Cloudshift", zone="hand") if blink else None
                self.assert_closed(session, watcher)
                if response is not None:
                    self.assert_closed(session, response)
                scenario.prepare_checkpoint(self, session, mana={"C": 1, "B": 1, "G": 1, "W": 2})
                life = {seat: session.state.players[seat].life for seat in "ABC"}
                self.cast_entrant(session, creature)
                original = session.state.cards[creature.object_id].logical_object_id
                self.target(session, "A", ["B"])
                trigger = session.state.stack[-1]
                self.assertEqual(watcher.object_id, trigger.source_object_id)
                self.assertEqual(2, trigger.context[OCCURRENCE_POWER_DAMAGE_CONTEXT]["power"])
                self.cast(session, "A", growth, [creature.ref])
                self.resolve_top(session)
                self.assertEqual(5, session.engine._numeric_stat(creature.object_id, "power"))
                if response is not None:
                    self.cast(session, "A", response, [creature.ref])
                    self.resolve_top(session)
                    self.assertNotEqual(original, session.state.cards[creature.object_id].logical_object_id)
                    old = next(item for item in session.state.stack if item.ref == trigger.ref)
                    snapshot = old.context[OCCURRENCE_POWER_DAMAGE_CONTEXT]
                    self.assertEqual(5, snapshot["power"])
                    self.assertEqual(original, snapshot["source"]["logical_object_id"])
                    self.target(session, "A", ["C"])
                session = self.replay(session, load=True)
                self.assertIsNone(self.resolve(session))
                self.assertEqual(life["B"] - 5, session.state.players["B"].life)
                self.assertEqual(life["C"] - (2 if blink else 0), session.state.players["C"].life)
                self.assertEqual(life["A"] + (7 if blink else 5), session.state.players["A"].life)
                self.replay(session, load=True)

    def test_warstorm_target_protection_and_damage_protection_use_distinct_sources(self):
        session = self.session(120822003)
        self.add(session.engine, "Warstorm Surge")
        creature = self.add(session.engine, "Child of Night", zone="hand")
        white = self.add(session.engine, "White Knight", seat="B")
        silver = self.add(session.engine, "Silver Knight", seat="B")
        for knight in (white, silver):
            self.assert_closed(session, knight)
        scenario.prepare_checkpoint(self, session, mana={"C": 1, "B": 1})
        before_life = session.state.players["A"].life
        self.cast_entrant(session, creature)
        decision = session.packet("pilot:A", full=True)["decision"]
        action = next(action for action in decision["legal_actions"] if action["id"] == "choose")
        legal = action["target_schema"]["legal_refs"]
        self.assertIn(white.ref, legal)
        self.assertNotIn(silver.ref, legal)
        before = authoritative_state_hash(session.state)
        rejected = session.act("pilot:A", {"action_id": "choose", "targets": [silver.ref]})
        self.assertFalse(rejected.ok)
        self.assertEqual(before, authoritative_state_hash(session.state))
        self.target(session, "A", [white.ref])
        self.assertIsNone(self.resolve(session))
        current = session.state.cards[white.object_id]
        self.assertEqual(("battlefield", 0), (current.zone, current.marked_damage))
        self.assertEqual(before_life, session.state.players["A"].life)
        self.replay(session, load=True)

    def test_stalking_vengeance_uses_the_other_creatures_predeath_snapshot(self):
        session = self.session(120822004)
        watcher = self.add(session.engine, "Stalking Vengeance")
        creature = self.add(session.engine, "Child of Night")
        growth = self.add(session.engine, "Giant Growth", zone="hand")
        wrath = self.add(session.engine, "Wrath of God", zone="hand")
        scenario.prepare_checkpoint(self, session, watcher, mana={"C": 2, "W": 2, "G": 1})
        original = creature.logical_object_id
        a_life, b_life = (session.state.players[seat].life for seat in "AB")
        self.cast(session, "A", growth, [creature.ref])
        self.resolve_top(session)
        self.cast(session, "A", wrath)
        self.resolve_top(session)
        self.target(session, "A", ["B"])
        trigger, = [item for item in session.state.stack if item.source_object_id == watcher.object_id]
        snapshot = trigger.context[OCCURRENCE_POWER_DAMAGE_CONTEXT]
        self.assertEqual((5, original), (snapshot["power"], snapshot["source"]["logical_object_id"]))
        self.assertEqual("graveyard", session.state.cards[watcher.object_id].zone)
        self.assertEqual("graveyard", session.state.cards[creature.object_id].zone)
        session = self.replay(session, load=True)
        self.assertIsNone(self.resolve(session))
        self.assertEqual(a_life + 5, session.state.players["A"].life)
        self.assertEqual(b_life - 5, session.state.players["B"].life)
        self.replay(session, load=True)

    def test_warstorm_uses_public_face_down_power_without_disclosing_identity(self):
        session = self.session(120822009)
        self.add(session.engine, "Warstorm Surge")
        card = self.add(session.engine, "Lumithread Field", zone="hand", ref="morph-entrant")
        scenario.prepare_checkpoint(self, session, card, mana={"C": 3})
        actions = session.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        offer = next(action for action in actions if action["id"] == f"cast-morph:{card.ref}")
        result = scenario.accepted_action(self, session.act, "pilot:A", {"action_id": offer["id"]})
        self.resolve_top(session)
        self.assertTrue(session.state.cards[card.object_id].face_down)
        self.target(session, "A", ["B"])
        snapshot = session.state.stack[-1].context[OCCURRENCE_POWER_DAMAGE_CONTEXT]
        self.assertEqual(2, snapshot["power"])
        self.assertIsNone(snapshot["source"].get("oracle_id"))
        before = session.state.players["B"].life
        self.assertIsNone(self.resolve(session))
        self.assertEqual(before - 2, session.state.players["B"].life)
        for seat in "BCD":
            packet = json.dumps(session.packet(f"pilot:{seat}", full=True))
            self.assertNotIn(card.printed_name, packet)
            self.assertNotIn(card.oracle_id, packet)
        self.replay(session, load=True)

    def test_flayer_checks_graveyard_owner_and_uses_the_new_creature_controller(self):
        session = self.session(120822005)
        watcher = self.add(session.engine, "Flayer of the Hatebound")
        creature = self.add(session.engine, "Child of Night", zone="graveyard", ref="own-graveyard")
        other = self.add(session.engine, "Child of Night", seat="B", zone="graveyard", ref="foreign-graveyard")
        spell = self.add(session.engine, "Rise of the Dark Realms", seat="B", zone="hand")
        for card in (watcher, spell):
            self.assert_closed(session, card)
        scenario.prepare_checkpoint(self, session, actor="B", active="B", mana={"C": 7, "B": 2})
        b_life, c_life = (session.state.players[seat].life for seat in "BC")
        self.cast(session, "B", spell)
        self.resolve_top(session)
        self.target(session, "A", ["C"])
        trigger, = [item for item in session.state.stack if item.source_object_id == watcher.object_id]
        snapshot = trigger.context[OCCURRENCE_POWER_DAMAGE_CONTEXT]["source"]
        self.assertEqual((creature.object_id, "B"), (snapshot["object_id"], snapshot["controller"]))
        self.assertIsNone(self.resolve(session))
        for entrant in (creature, other):
            self.assertEqual("B", session.state.cards[entrant.object_id].controller)
        self.assertEqual(b_life + 2, session.state.players["B"].life)
        self.assertEqual(c_life - 2, session.state.players["C"].life)
        self.replay(session, load=True)

    def test_pyrogoyf_reads_updated_graveyard_types_and_excludes_other_subtypes(self):
        session = self.session(120822006)
        watcher = self.add(session.engine, "Pyrogoyf", zone="hand")
        other = self.add(session.engine, "Child of Night", zone="hand")
        growth = self.add(session.engine, "Giant Growth", zone="hand")
        self.add(session.engine, "Generic Bound Plains", zone="graveyard", ref="land-in-graveyard")
        self.add(session.engine, "Wrath of God", seat="B", zone="graveyard")
        scenario.prepare_checkpoint(self, session, watcher, mana={"C": 5, "R": 1, "G": 4, "B": 5})
        before = session.state.players["B"].life
        self.cast_entrant(session, watcher)
        self.assertEqual(2, session.engine._numeric_stat(watcher.object_id, "power"))
        self.target(session, "A", ["B"])
        self.cast(session, "A", growth, [watcher.ref])
        self.resolve_top(session)
        self.assertEqual(6, session.engine._numeric_stat(watcher.object_id, "power"))
        self.assertIsNone(self.resolve(session))
        self.assertEqual(before - 6, session.state.players["B"].life)
        self.cast(session, "A", other)
        self.assertIsNone(self.resolve(session))
        self.assertEqual(before - 6, session.state.players["B"].life)
        self.replay(session, load=True)

    def test_electropotence_announces_target_before_payment(self):
        for pay in (False, True):
            with self.subTest(pay=pay):
                session = self.session(120822007 + pay)
                watcher = self.add(session.engine, "Electropotence")
                creature = self.add(session.engine, "Child of Night", zone="hand")
                scenario.prepare_checkpoint(self, session, watcher, mana={"C": 3, "B": 1, "R": 1})
                a_life, b_life = (session.state.players[seat].life for seat in "AB")
                self.cast_entrant(session, creature)
                self.target(session, "A", ["B"])
                self.assertEqual("semantic.choice", self.resolve(session).kind)
                self.assertEqual(["B"], session.state.stack[-1].targets)
                self.assertEqual(b_life, session.state.players["B"].life)
                session = self.replay(session, load=True)
                result = scenario.accepted_action(self, session.act, "pilot:A", {"action_id": "choose", "pay": pay})
                self.assertIsNone(self.resolve(session))
                self.assertEqual(a_life + (2 if pay else 0), session.state.players["A"].life)
                self.assertEqual(b_life - (2 if pay else 0), session.state.players["B"].life)
                self.replay(session, load=True)


class ApexAltisaurFightTests(InheritedNativeFixture, unittest.TestCase):
    setUpClass = native_fixture.bound_native_database_setup(
        filename='apex-altisaur.sqlite3',
        sources=('bound-effect-program-cards.json', 'apex-altisaur-cards.json'),
        deck_name='Optional source fights',
    )

    def test_both_fight_nodes_keep_optional_targets_and_received_incarnation(self):
        record = self.db.lookup("Apex Altisaur")
        ir = compile_oracle_card(record, capability_registry=self.registry, capability_profile="commander_review")
        self.assertEqual("exact", ir.status, ir.material_residuals)
        entry, enrage = ir.faces[0].nodes
        self.assertEqual("damage.received", enrage.event)
        self.assertEqual((1, 2), (entry.span.line, enrage.span.line))
        self.assertEqual(entry.effects, enrage.effects)
        self.assertEqual(entry.target_schema, enrage.target_schema)
        group, = enrage.target_schema["groups"]
        self.assertEqual((0, 1, "opponent"), (group["min"], group["max"], group["controller_relation"]))
        self.assertIn("trigger.event.normalized_received_damage", enrage.capability_dependencies)
        from quorune.ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
        from quorune.compiler.fixed_public_event_trigger_bindings import fixed_public_event_binding_spec

        binding = fixed_public_event_binding_spec(record.oracle_text.splitlines()[1].split(" — ", 1)[1])
        self.assertEqual(
            [
                {"field": "target_kind", "op": "eq", "value": "permanent"},
                {"field": "target", "op": "eq", "value": "$source.ref"},
                {"field": "target_logical_object_id", "op": "eq", "value": "$source.logical_object_id"},
            ],
            binding.condition["all"],
        )
        self.assertIn(CURRENT_ABILITY_FRAGMENT_COVERAGE, enrage.runtime_coverage)

    def enter_altisaur(self, game, altisaur):
        self.assert_closed(game, altisaur)
        self.cast(game, "A", altisaur)
        self.resolve_top(game)
        self.assertEqual("semantic.target", game.state.pending_decision.kind)

    def test_actual_fights_repeat_enrage_and_allow_zero_targets_in_exact_replay(self):
        game = self.session(701140851)
        altisaur = self.add(game.engine, "Apex Altisaur", zone="hand")
        first = self.add(game.engine, "Grizzly Bears", seat="B", ref="apex-first-bear")
        second = self.add(game.engine, "Grizzly Bears", seat="C", ref="apex-second-bear")
        spare = self.add(game.engine, "Grizzly Bears", seat="D", ref="apex-spare-bear")
        friendly = self.add(game.engine, "Grizzly Bears", ref="apex-friendly-bear")
        scenario.prepare_checkpoint(self, game, mana={"C": 7, "G": 2})

        self.enter_altisaur(game, altisaur)
        before = authoritative_state_hash(game.state)
        for illegal in ([friendly.ref], [first.ref, second.ref]):
            self.assertFalse(game.act("pilot:A", {"action_id": "choose", "targets": illegal}).ok)
            self.assertEqual(before, authoritative_state_hash(game.state))
        self.target(game, "A", [first.ref])
        self.resolve_top(game)
        self.assertEqual("graveyard", game.state.cards[first.object_id].zone)
        self.assertEqual(2, game.state.cards[altisaur.object_id].marked_damage)
        self.assertEqual("semantic.target", game.state.pending_decision.kind)
        game = self.replay(game, load=True)

        self.target(game, "A", [second.ref])
        self.resolve_top(game)
        self.assertEqual("graveyard", game.state.cards[second.object_id].zone)
        self.assertEqual(4, game.state.cards[altisaur.object_id].marked_damage)
        self.target(game, "A", [])
        self.resolve_top(game)
        self.assertEqual(4, game.state.cards[altisaur.object_id].marked_damage)
        self.assertEqual(0, game.state.cards[spare.object_id].marked_damage)
        self.assertEqual([], game.state.stack)
        self.replay(game, load=True)

    def test_actual_fight_rechecks_each_original_participant_after_cloudshift(self):
        for blink_source in (False, True):
            with self.subTest(blink_source=blink_source):
                game = self.session(701140852 + blink_source)
                altisaur = self.add(game.engine, "Apex Altisaur", zone="hand")
                opponent = self.add(game.engine, "Grizzly Bears", seat="B")
                seat = "A" if blink_source else "B"
                cloudshift = self.add(game.engine, "Cloudshift", seat=seat, zone="hand")
                self.add(game.engine, "Generic Bound Plains", seat=seat, ref="apex-response-plains")
                scenario.prepare_checkpoint(self, game, mana={"C": 7, "G": 2})
                self.enter_altisaur(game, altisaur)
                self.target(game, "A", [opponent.ref])

                blinked = altisaur if blink_source else opponent
                original = game.state.cards[blinked.object_id].logical_object_id
                self.cast(game, seat, cloudshift, [blinked.ref])
                self.resolve_top(game)
                self.assertNotEqual(original, game.state.cards[blinked.object_id].logical_object_id)
                if blink_source:
                    self.target(game, "A", [])
                    self.resolve_top(game)
                game = self.replay(game, load=True)
                self.resolve_top(game)
                for participant in (altisaur, opponent):
                    self.assertEqual("battlefield", game.state.cards[participant.object_id].zone)
                    self.assertEqual(0, game.state.cards[participant.object_id].marked_damage)
                self.assertEqual([], game.state.stack)
                self.replay(game, load=True)

    def test_prevented_or_zero_reciprocal_damage_creates_no_actual_enrage(self):
        for prevent in (False, True):
            with self.subTest(prevent=prevent):
                game = self.session(701140854 + prevent)
                altisaur = self.add(game.engine, "Apex Altisaur", zone="hand")
                opponent = self.add(game.engine, "Samite Healer" if prevent else "Wall of Omens", seat="B")
                opponent.acquired_control_turn_count = -1
                self.add(game.engine, "Grizzly Bears", seat="C", ref="apex-spare-trigger-target")
                scenario.prepare_checkpoint(self, game, mana={"C": 7, "G": 2})
                self.enter_altisaur(game, altisaur)
                self.target(game, "A", [opponent.ref])
                if prevent:
                    self.priority(game, "B")
                    ability, = game.engine._activated_abilities(game.state.cards[opponent.object_id])
                    result = scenario.accepted_action(self, game.act, "pilot:B", {
                        "action_id": f"activate:{opponent.ref}:{ability.ability_id}",
                        "targets": [altisaur.ref],
                        "pay": "auto",
                    })
                    self.resolve_top(game)
                self.resolve_top(game)
                self.assertEqual("graveyard", game.state.cards[opponent.object_id].zone)
                self.assertEqual(0, game.state.cards[altisaur.object_id].marked_damage)
                self.assertEqual("priority", game.state.pending_decision.kind)
                self.assertEqual([], game.state.stack)
                self.replay(game, load=True)


class ChampionOfThePathOpponentDamageTests(InheritedNativeFixture, unittest.TestCase):
    """Verify untargeted entering-creature power damage to each opponent with LKI and guards."""

    CHAMPION_NAME = "Champion of the Path"
    ELEMENTAL_NAME = "Test Entering Elemental"
    NON_ELEMENTAL_NAME = "Test Entering Bear"

    def _build_env(self, tmp):
        fixture = Path(tmp) / "champion.json"
        fixture.write_text(json.dumps({
            "schema_version": 1,
            "source": "Pinned Champion of the Path witness",
            "cards": [
                {
                    "oracle_id": "fixture:champion-of-the-path",
                    "name": self.CHAMPION_NAME,
                    "mana_cost": "{3}{R}", "cmc": 4.0,
                    "type_line": "Creature — Elemental Warrior",
                    "oracle_text": (
                        "As an additional cost to cast this spell, behold an Elemental and exile it. "
                        "(Choose an Elemental you control or reveal one from your hand, then exile it.)\n"
                        "Whenever another Elemental you control enters, it deals damage equal to its power to each opponent.\n"
                        "When this creature leaves the battlefield, return the exiled card to its owner's hand."
                    ),
                    "power": "3", "toughness": "4", "loyalty": None, "defense": None,
                    "colors": ["R"], "color_identity": ["R"], "keywords": [],
                    "produced_mana": [], "layout": "normal", "legalities": {"commander": "legal"},
                    "released_at": "2026-01-01",
                },
                {
                    "oracle_id": "fixture:test-entering-elemental",
                    "name": self.ELEMENTAL_NAME,
                    "mana_cost": "{2}{R}", "cmc": 3.0, "type_line": "Creature — Elemental",
                    "oracle_text": "", "power": "4", "toughness": "2",
                    "loyalty": None, "defense": None, "colors": ["R"], "color_identity": ["R"],
                    "keywords": [], "produced_mana": [], "layout": "normal",
                    "legalities": {"commander": "legal"}, "released_at": "2026-01-01",
                },
                {
                    "oracle_id": "fixture:test-entering-bear",
                    "name": self.NON_ELEMENTAL_NAME,
                    "mana_cost": "{1}{G}", "cmc": 2.0, "type_line": "Creature — Bear",
                    "oracle_text": "", "power": "2", "toughness": "2",
                    "loyalty": None, "defense": None, "colors": ["G"], "color_identity": ["G"],
                    "keywords": [], "produced_mana": [], "layout": "normal",
                    "legalities": {"commander": "legal"}, "released_at": "2026-01-01",
                },
            ],
        }), encoding="utf-8")
        db_path = Path(tmp) / "champion.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures/bound-effect-program-cards.json", fixture], db_path)
        db = CardDatabase(db_path)
        registry = load_default_capability_registry()
        commander = "Generic Bound Commander"
        deck = DeckDefinition("Champion of the Path witness", [
            DeckEntry(commander, 1, "commander"), DeckEntry("Generic Bound Plains", 30),
        ], [commander])
        return db, registry, deck

    def test_occurrence_power_opponent_damage_guards_fail_closed(self):
        from quorune.card_programs.adapters import _compile_best_available_card_program_from_ir
        from quorune.card_programs.binding import bind_card_program_runtime
        from quorune.creature_power_damage_model import (
            occurrence_power_opponent_damage_effect, validate_occurrence_power_opponent_damage,
        )
        from quorune.rules.creature_power_damage_capability_shapes import _occurrence_power_damage_capabilities
        from quorune.rules.source_power_opponent_damage import source_power_opponent_damage_program_dependencies
        from quorune.semantics import SemanticRegistry

        with tempfile.TemporaryDirectory() as tmp:
            db, registry, _deck = self._build_env(tmp)
            try:
                record = db.lookup(self.CHAMPION_NAME, fuzzy=False)
                ir = compile_oracle_card(record, capability_registry=registry, capability_profile="commander_review")
                self.assertEqual("exact", ir.status, ir.material_residuals)
                class NoRulings:
                    def rulings(self, card): return ()
                program = _compile_best_available_card_program_from_ir(
                    NoRulings(), record, ir, semantic_registry=SemanticRegistry(),
                    capability_registry=registry, capability_profile="commander_review",
                )
                result = bind_card_program_runtime(program, capability_registry=registry, profile="commander_review")
                self.assertTrue(result["strict_capability_ready"], result["blockers"])
                trigger, = (a for a in program.abilities if a.event == "permanent.enter")
                expected = occurrence_power_opponent_damage_effect()
                self.assertEqual([expected], trigger.effects)
                self.assertEqual((), source_power_opponent_damage_program_dependencies(trigger))
                self.assertTrue(_occurrence_power_damage_capabilities(expected, None, ("cr-120-damage",)))
                self.assertEqual((), _occurrence_power_damage_capabilities(expected, {"groups": []}, ("cr-120-damage",)))
                self.assertEqual((), _occurrence_power_damage_capabilities(expected, None, ()))
                with self.assertRaises(ValueError):
                    validate_occurrence_power_opponent_damage({**expected, "target": "$target.0"})
                with self.assertRaises(ValueError):
                    validate_occurrence_power_opponent_damage({**expected, "schema_version": True})
            finally:
                db.close()

    def test_champion_deals_entering_elemental_power_to_each_opponent_with_lki_and_replay(self):
        from quorune.creature_power_damage_model import OCCURRENCE_POWER_DAMAGE_CONTEXT

        with tempfile.TemporaryDirectory() as tmp:
            db, registry, deck = self._build_env(tmp)
            try:
                self.db, self.registry, self.deck = db, registry, deck
                game = self.session(94827223)
                champion = self.add(game.engine, self.CHAMPION_NAME, ref="champion")
                entrant = self.add(game.engine, self.ELEMENTAL_NAME, zone="hand", ref="elemental-entrant")
                bear = self.add(game.engine, self.NON_ELEMENTAL_NAME, zone="hand", ref="bear-entrant")
                bounce = self.add(game.engine, "Unsummon", seat="B", zone="hand")
                game.state.players["B"].mana_pool["U"] = 1
                scenario.prepare_checkpoint(self, game, champion, mana={"C": 3, "R": 1, "G": 1})
                before = {seat: game.state.players[seat].life for seat in "ABCD"}
                # Non-Elemental does NOT trigger Champion.
                self.cast_for(game, "A", bear)
                self.resolve_top(game)
                self.assertEqual([], list(game.state.stack))
                self.assertEqual(before, {seat: game.state.players[seat].life for seat in "ABCD"})
                # Entering Elemental triggers Champion; snapshot is the Elemental (power 4).
                self.cast_for(game, "A", entrant)
                self.resolve_top(game)
                trigger = game.state.stack[-1]
                self.assertEqual(champion.object_id, trigger.source_object_id)
                snapshot = trigger.context[OCCURRENCE_POWER_DAMAGE_CONTEXT]
                self.assertEqual(4, snapshot["power"])
                self.assertEqual(entrant.object_id, snapshot["source"]["object_id"])
                # Even if the entering Elemental leaves before resolution, LKI deals 4 to each opponent.
                self.cast_for(game, "B", bounce, [entrant.ref])
                self.resolve_top(game)
                self.assertEqual("hand", game.state.cards[entrant.object_id].zone)
                game = self.replay(game, load=True)
                self.resolve_top(game)
                self.assertEqual(before["A"], game.state.players["A"].life)
                for seat in "BCD":
                    self.assertEqual(before[seat] - 4, game.state.players[seat].life)
                self.replay(game, load=True)
            finally:
                db.close()
