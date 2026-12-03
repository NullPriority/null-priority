from __future__ import annotations

from common import fixture_card_named

from copy import deepcopy
import json
from pathlib import Path
import tempfile
import unittest
from unittest import mock

from common import ROOT, keep_all, make_session, load_fixture_decks
from inherited_composition_fixture import InheritedNativeFixture
from quorune.ability_fragments import StaticComponentSpec
from dataclasses import replace
from quorune.attachments import attach_objects
from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.class_levels import CLASS_REMINDER_TEXT
from quorune.compiler.class_context_nodes import CLASS_TURN_EQUIPPED_KEYWORDS_TEMPLATE
from quorune.projection import StateProjector
from quorune.rules.evidence import _capability_validation_snapshot
from quorune.semantics import SemanticRegistry
from quorune.session import CommanderSession
from quorune.carddb import CardDatabase, CardRecord
from quorune.continuous_effect_state import commit_continuous_effect
from quorune.counter_placement import place_counters_on_refs
from quorune.continuous_effects import (
    ContinuousEffect,
    ContinuousEffectDuration,
    ContinuousEffectOrigin,
    ContinuousObjectIdentity,
    ContinuousOperation,
    Layer,
)
from quorune.deck import DeckDefinition, DeckEntry
from quorune.engine import CommanderEngine, TURN_STEPS
from quorune.model import CardInstance, GameConfig, GameState, PlayerState, TurnEntry
from quorune.oracle_ir import compile_oracle_card, register_generated_programs
from quorune.record import (
    authoritative_state_hash,
    checkpoint_envelope,
    replay_record,
)
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry
from scripts.build_test_database import build_fixture_database


REGISTRY_PATH = ROOT / "quorune" / "rules" / "capability-registry.json"
FIXTURE_PATH = ROOT / "tests" / "fixtures" / "class-lifecycle-cards.json"
CAPABILITY = "permanent.class.fixed_lifecycle"
CLASS_ACTIVATION_HANDLER = "ability.activated.class-level.v1"
STATIC_SCOPE_HANDLER = "ability.static.component-scope.v1"
REMINDER_TEMPLATE = "class-lifecycle-reminder-v1"
ACTIVATION_TEMPLATE = "class-level-activation-v1"
SCOPE_TEMPLATE = "class-level-static-scope-v1"


def trusted_registry() -> CapabilityRegistry:
    registry = CapabilityRegistry.from_path(REGISTRY_PATH)
    registry.mark_evidence_verified("0" * 64)
    return registry


def class_record(
    oracle_text: str,
    *,
    name: str = "Constructed Class",
    layout: str = "class",
    type_line: str = "Enchantment — Class",
    keywords: tuple[str, ...] = ("Hexproof", "Lifelink", "Vigilance"),
) -> CardRecord:
    return CardRecord(
        oracle_id=f"fixture:{name.casefold().replace(' ', '-')}",
        name=name,
        mana_cost="{1}{W}",
        mana_value=2.0,
        type_line=type_line,
        oracle_text=oracle_text,
        power=None,
        toughness=None,
        loyalty=None,
        defense=None,
        colors=("W",),
        color_identity=("W",),
        keywords=keywords,
        produced_mana=(),
        layout=layout,
        released_at="2026-01-01",
        legalities={"commander": "legal"},
        faces=(),
        raw={},
    )


CLASS_TEXT = (
    "(Gain the next level as a sorcery to add its ability.)\n"
    "Hexproof\n"
    "{1}{W}: Level 2\n"
    "Lifelink\n"
    "{2}{W}: Level 3\n"
    "Vigilance"
)
SCHOLAR_CLASS_TEXT = (
    "(Gain the next level as a sorcery to add its ability.)\n"
    "You have no maximum hand size.\n"
    "{1}{U}: Level 2\n"
    "When this Class becomes level 2, draw two cards.\n"
    "{2}{U}: Level 3\n"
    "Vigilance"
)
REPLACEMENT_CLASS_TEXT = (
    "(Gain the next level as a sorcery to add its ability.)\n"
    "If you would put one or more counters on a permanent or player, put "
    "twice that many of each of those kinds of counters on that permanent "
    "or player instead.\n"
    "{W}: Level 2\n"
    "Lifelink\n"
    "{2}{W}: Level 3\n"
    "Vigilance"
)


def focused_database(directory: str) -> CardDatabase:
    database = Path(directory) / "class-lifecycle.sqlite3"
    build_fixture_database(
        [
            ROOT / "tests" / "fixtures" / "scryfall-exact-lists.json",
            FIXTURE_PATH,
        ],
        database,
    )
    return CardDatabase(database)


class ClassLifecycleCompilerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.registry_value = json.loads(REGISTRY_PATH.read_text(encoding="utf-8"))
        cls.capabilities = trusted_registry()

    def compile(self, record: CardRecord, *, registry=None):
        return compile_oracle_card(
            record,
            capability_registry=registry or self.capabilities,
            capability_profile="commander_review",
        )

    def test_class_structure_compiles_three_lifecycle_nodes_and_scoped_children(self):
        compiled = self.compile(class_record(CLASS_TEXT))

        self.assertEqual("exact", compiled.status, compiled.to_dict())
        nodes = compiled.faces[0].nodes
        lifecycle = [
            node
            for node in nodes
            if node.template_id
            in {REMINDER_TEMPLATE, ACTIVATION_TEMPLATE, SCOPE_TEMPLATE}
        ]
        self.assertEqual(5, len(lifecycle))
        reminder = next(node for node in lifecycle if node.template_id == REMINDER_TEMPLATE)
        self.assertEqual("reminder_text", reminder.kind)
        self.assertEqual("none", reminder.event)
        level_nodes = [node for node in lifecycle if node.template_id == ACTIVATION_TEMPLATE]
        self.assertEqual([2, 3], [node.effects[0]["level"] for node in level_nodes])
        self.assertEqual(
            ["$source.zone_object", "$source.zone_object"],
            [node.effects[0]["card"] for node in level_nodes],
        )
        self.assertEqual(
            [{"GENERIC": 1, "W": 1, "U": 0, "B": 0, "R": 0, "G": 0, "C": 0},
             {"GENERIC": 2, "W": 1, "U": 0, "B": 0, "R": 0, "G": 0, "C": 0}],
            [node.cost["mana"] for node in level_nodes],
        )
        for node in level_nodes:
            self.assertIn(CAPABILITY, node.capability_dependencies)
            self.assertIn("current_ability_fragment_required", node.runtime_coverage)
            handler_ids = {handler["handler_id"] for handler in node.handlers}
            self.assertEqual({CLASS_ACTIVATION_HANDLER}, handler_ids)
        scope_nodes = [
            node for node in lifecycle if node.template_id == SCOPE_TEMPLATE
        ]
        self.assertEqual(2, len(scope_nodes))
        for level, node in zip((2, 3), scope_nodes, strict=True):
            self.assertEqual(
                {STATIC_SCOPE_HANDLER},
                {handler["handler_id"] for handler in node.handlers},
            )
            scope = next(
                handler["fragment"]["value"]
                for handler in node.handlers
                if handler["handler_id"] == STATIC_SCOPE_HANDLER
            )
            self.assertEqual(
                {
                    "kind": "source_numeric_designation_at_least",
                    "designation": "class_level",
                    "minimum": level,
                },
                scope["applicability"],
            )
            self.assertTrue(scope["child_semantic_keys"])

    def test_class_grammar_exclusions_remain_residual(self):
        variants = (
            class_record(CLASS_TEXT, layout="normal"),
            class_record(CLASS_TEXT, type_line="Enchantment — Room"),
            class_record(CLASS_TEXT.replace("Gain the next level", "Advance")),
            class_record(CLASS_TEXT.replace("{1}{W}: Level 2", "{X}{W}: Level 2")),
            class_record(CLASS_TEXT.replace("{1}{W}: Level 2", "Pay 2 life: Level 2")),
            class_record(CLASS_TEXT.replace("Level 2", "Level 3", 1)),
            class_record(CLASS_TEXT.replace("{2}{W}: Level 3\nVigilance", "")),
            class_record(CLASS_TEXT + "\n{3}{W}: Level 4\nTrample"),
            class_record(
                "Level up {1}{W}\nLEVEL 1-2\n2/2\nLEVEL 3+\n3/3",
                layout="leveler",
                type_line="Creature — Human",
                keywords=("Level Up",),
            ),
            class_record(
                "Prototype {X}{W} — 2/2",
                layout="prototype",
                type_line="Artifact Creature — Construct",
                keywords=("Prototype",),
            ),
        )
        for record in variants:
            with self.subTest(layout=record.layout, type_line=record.type_line):
                compiled = self.compile(record)
                self.assertFalse(
                    any(
                        node.template_id
                        in {REMINDER_TEMPLATE, ACTIVATION_TEMPLATE, SCOPE_TEMPLATE}
                        for face in compiled.faces
                        for node in face.nodes
                    )
                )
                if record.layout != "leveler":
                    self.assertNotEqual("exact", compiled.status)
                    self.assertTrue(compiled.material_residuals)

    def test_supported_prototype_form_does_not_become_class_lifecycle(self):
        compiled = self.compile(class_record("Prototype {1}{W} — 2/2", layout="prototype",
            type_line="Artifact Creature — Construct", keywords=("Prototype",)))
        self.assertEqual("exact", compiled.status)
        self.assertTrue(any("casting.prototype.characteristics" in node.capability_dependencies
            for face in compiled.faces for node in face.nodes))
        self.assertFalse(any(node.template_id in {REMINDER_TEMPLATE, ACTIVATION_TEMPLATE, SCOPE_TEMPLATE}
            for face in compiled.faces for node in face.nodes))

    def test_class_level_trigger_and_no_maximum_hand_size_compile_exactly(self):
        compiled = self.compile(
            class_record(
                SCHOLAR_CLASS_TEXT,
                name="Constructed Scholar Class",
                keywords=("Vigilance",),
            )
        )
        self.assertEqual("exact", compiled.status, compiled.to_dict())
        nodes = compiled.faces[0].nodes
        self.assertTrue(
            any(node.template_id == "no-maximum-hand-size-v1" for node in nodes)
        )
        trigger = next(
            node
            for node in nodes
            if node.template_id == "class-level-change-trigger-v1"
        )
        self.assertEqual("permanent.class_level_changed.self", trigger.event)
        self.assertEqual(
            {"field": "level", "op": "eq", "value": 2},
            trigger.event_condition,
        )
        self.assertEqual(
            (
                {
                    "op": "draw",
                    "player": "$controller",
                    "count": 2,
                    "private": True,
                },
            ),
            trigger.effects,
        )
        self.assertIn("current_ability_fragment_required", trigger.runtime_coverage)
        adjusted = self.compile(class_record(SCHOLAR_CLASS_TEXT.replace(
            "You have no maximum hand size.", "Your maximum hand size is increased by two."),
            name="Constructed Adjusted Scholar Class", keywords=("Vigilance",)))
        self.assertEqual("exact", adjusted.status)
        self.assertTrue(any("hand.cleanup.fixed_adjustment" in node.capability_dependencies
            for node in adjusted.faces[0].nodes))
        for unsupported in (
            SCHOLAR_CLASS_TEXT.replace(
                "You have no maximum hand size.",
                "Your maximum hand size is increased by the number of creatures you control.",
            ),
            SCHOLAR_CLASS_TEXT.replace(
                "You have no maximum hand size.",
                "You have no maximum hand size during your turn.",
            ),
            SCHOLAR_CLASS_TEXT.replace(
                "When this Class becomes level 2",
                "Whenever this Class becomes level 2",
            ),
            SCHOLAR_CLASS_TEXT.replace(
                "When this Class becomes level 2",
                "When this Class becomes level 4",
            ),
        ):
            with self.subTest(unsupported=unsupported):
                rejected = self.compile(
                    class_record(
                        unsupported,
                        name="Unsupported Scholar Class",
                        keywords=("Vigilance",),
                    )
                )
                self.assertNotEqual("exact", rejected.status)

    def test_class_capability_and_compiler_mutations_fail_closed(self):
        value = deepcopy(self.registry_value)
        capability = next(row for row in value["capabilities"] if row["id"] == CAPABILITY)
        capability["status"] = "blocked"
        capability["blockers"] = ["focused mutation witness"]
        registry = CapabilityRegistry(value)
        registry.mark_evidence_verified("0" * 64)
        blocked = self.compile(class_record(CLASS_TEXT), registry=registry)
        self.assertNotEqual("exact", blocked.status)

        def assert_exact() -> None:
            self.assertEqual("exact", self.compile(class_record(CLASS_TEXT)).status)

        assert_exact()
        with mock.patch(
            "quorune.oracle_ir._class_context.parse_class_context",
            return_value=None,
        ):
            with self.assertRaises(AssertionError):
                assert_exact()

class ClassLifecycleRuntimeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.temporary = tempfile.TemporaryDirectory()
        cls.db = focused_database(cls.temporary.name)
        cls.mishra, cls.zimone = load_fixture_decks(cls.db)
        cls.capabilities = trusted_registry()

    @classmethod
    def tearDownClass(cls) -> None:
        cls.db.close()
        cls.temporary.cleanup()

    def session(self, seed: int, *, players: int = 2):
        session = make_session(
            self.db,
            self.mishra,
            self.zimone,
            players=players,
            seed=seed,
            auto_pass_empty=False,
        )
        keep_all(session)
        session.engine.permissions.invalidate_current()
        session.engine.state.pending_decision = None
        session.engine.state.priority_player = None
        session.engine.state.priority_passes = []
        session.engine.state.stack.clear()
        session.engine.state.pending_trigger_batches.clear()
        session.commands.clear()
        session.decisions.clear()
        return session

    def add_class(
        self,
        session,
        *,
        ref: str = "A-class",
        name: str = "Generic Training Class",
    ) -> CardInstance:
        engine = session.engine
        record = self.db.lookup(name)
        card = CardInstance(
            object_id=f"fixture:{ref}",
            ref=ref,
            oracle_id=record.oracle_id,
            printed_name=record.name,
            owner="A",
            controller="A",
            zone="battlefield",
            zone_timestamp=engine._next_zone_timestamp(),
            acquired_control_turn_count=-1,
            known_to=list(engine.seats),
            revealed_to=list(engine.seats),
        )
        engine.state.cards[card.object_id] = card
        engine.state.players["A"].zones["battlefield"].append(card.object_id)
        register_generated_programs(
            self.db,
            engine.semantics,
            (record,),
            trust_level="provisional",
            capability_registry=self.capabilities,
            capability_profile=engine.state.config.review_profile,
            promote_exact_runtime_handlers=True,
            promote_exact_trigger_programs=True,
            promote_exact_effect_programs=True,
            promote_exact_capability_declarations=True,
        )
        return card

    @staticmethod
    def prepare_priority(session, *, mana: int = 8) -> None:
        engine = session.engine
        for symbol in ("B", "C", "G", "R", "U", "W"):
            engine.state.players["A"].mana_pool[symbol] = mana
        engine.state.active_player = "A"
        engine.state.started = True
        engine.state.phase = "precombat_main"
        engine.state.step = "main"
        engine.state.priority_passes = []
        engine.state.pending_decision = None
        engine.state.priority_player = None
        engine.permissions.invalidate_current()
        engine._grant_priority("A")
        engine.pump()

    @staticmethod
    def class_abilities(engine, source: CardInstance):
        return {
            int(ability.effect_text.rsplit(" ", 1)[1]): ability
            for ability in engine._activated_abilities(source)
            if ability.effect_text.startswith("Level ")
        }

    @staticmethod
    def action_ids(session, *, seat: str = "A") -> set[str]:
        decision = session.packet(f"pilot:{seat}", full=True)["decision"]
        if decision is None:
            return set()
        return {
            row["id"]
            for row in decision["ctx"]["legal"]["actions"]
        }

    @staticmethod
    def resolve_top(engine) -> None:
        engine.permissions.invalidate_current()
        engine.state.pending_decision = None
        engine.state.priority_player = None
        engine._prepare_stack_resolution()

    @staticmethod
    def pass_until_empty(session, *, limit: int = 48) -> None:
        for _ in range(limit):
            if not session.state.stack and not session.state.pending_trigger_batches:
                return
            principals = session.pending_principals()
            if not principals:
                session.engine._grant_priority(session.state.active_player)
                principals = session.pending_principals()
            if not principals:
                raise AssertionError("Class resolution stopped without a decision")
            result = session.act(principals[0], {"action_id": "pass"})
            if not result.ok:
                raise AssertionError(result.summary)
        raise AssertionError("Class resolution did not converge")

    def activate(self, session, source: CardInstance, level: int):
        ability = self.class_abilities(session.engine, source)[level]
        action_id = f"activate:{source.ref}:{ability.ability_id}"
        result = session.act("pilot:A", {"action_id": action_id})
        self.assertTrue(result.ok, result.summary)
        return action_id

    def test_printed_counter_replacement_and_class_ward_require_their_current_owners(self):
        from quorune.rules.capabilities import CapabilityRegistry

        cards = tuple(self.db.lookup(name,fuzzy=False) for name in
                      ("Lae'zel, Vlaakith's Champion", "Innkeeper's Talent"))
        options={"capability_registry":self.capabilities,"capability_profile":"commander_review"}
        for card in cards:
            exact=compile_oracle_card(card,**options)
            self.assertEqual("exact",exact.status,exact.material_residuals)
        raw=json.loads((ROOT/"quorune/rules/capability-registry.json").read_bytes())
        for capability,expected in (
            ("counter.placement.quantity_replacement",(False,False)),
            ("counter.placement.mixed_controlled_recipients_plus_one",(False,True)),
            ("continuous.ability.fixed_query_keyword_grant",(True,False)),
        ):
            with self.subTest(capability=capability):
                edited={**raw,"capabilities":[
                    {**row,"status":"blocked","blockers":["Scope owner withdrawn"]}
                    if row["id"]==capability else row for row in raw["capabilities"]
                ]}
                withdrawn=CapabilityRegistry(edited)
                withdrawn.mark_evidence_verified("0"*64)
                statuses=tuple(compile_oracle_card(card,capability_registry=withdrawn,
                    capability_profile="commander_review").status=="exact" for card in cards)
                self.assertEqual(expected,statuses)

    def _placing_replacement_replay(self, session, *, reload=False):
        from quorune.session import CommanderSession

        expected=authoritative_state_hash(session.state)
        with tempfile.TemporaryDirectory() as temporary:
            directory=Path(temporary)/"controller-counter-replacements"
            session.save(directory)
            proof=replay_record(directory,self.db,verify=True)
            self.assertTrue(proof["ok"],proof)
            self.assertEqual(expected,proof["final_state_hash"])
            if reload:
                session=CommanderSession.load(self.db,directory)
                self.assertEqual(expected,authoritative_state_hash(session.state))
        return session

    def test_actual_innkeeper_levels_gate_ward_and_both_placing_replacements_order_and_replay(self):
        from quorune.semantic_runtime.counter_replacements import collect_counter_placement_replacement_effects
        from quorune.trigger_participation import WardSpec

        for plus_first in (False, True):
            with self.subTest(plus_first=plus_first):
                session=self.session(71651+int(plus_first),players=4)
                engine=session.engine
                talent=self.add_class(session,ref="proof-innkeeper",name="Innkeeper's Talent")
                laezel=self.add_class(session,ref="proof-laezel",name="Lae'zel, Vlaakith's Champion")
                own=self.add_class(session,ref="proof-own-creature",name="Grizzly Bears")
                artifact=self.add_class(session,ref="proof-own-artifact",name="Sol Ring")
                foreign=self.add_class(session,ref="proof-opposing-creature",name="Grizzly Bears")
                empty=self.add_class(session,ref="proof-no-counter",name="Mind Stone")
                clasp=self.add_class(session,ref="proof-proliferate",name="Contagion Clasp")
                engine.change_control(foreign.object_id,"B",reason="Counter replacement opponent fixture")
                own.counters["+1/+1"]=1
                artifact.counters["charge"]=1
                foreign.counters["+1/+1"]=1
                session.state.players["A"].poison=1
                session.state.players["A"].energy=1
                session.state.players["B"].poison=1
                self.prepare_priority(session)
                session.initial_checkpoint=checkpoint_envelope(session.state)
                session.commands.clear();session.decisions.clear()

                def ward(ref):
                    return [fragment.generic_cost for fragment in engine._effective_ability_fragments(ref)
                            if isinstance(fragment,WardSpec)]

                def providers():
                    return {effect.source_id for effect in collect_counter_placement_replacement_effects(engine)}

                self.assertEqual([],ward(artifact))
                self.assertIn(laezel.ref,providers())
                self.assertNotIn(talent.ref,providers())
                self.activate(session,talent,2)
                self.pass_until_empty(session)
                self.assertEqual(2,talent.class_level)
                self.assertEqual([1],ward(own))
                self.assertEqual([1],ward(artifact))
                for exempt in (foreign,empty,talent):
                    self.assertEqual([],ward(exempt))
                self.assertNotIn(talent.ref,providers())
                self.activate(session,talent,3)
                self.pass_until_empty(session)
                self.assertEqual(3,talent.class_level)
                self.assertEqual([1],ward(artifact))
                self.assertIn(talent.ref,providers())
                ability,=(choice for choice in engine._activated_abilities(clasp)
                          if choice.effect_text.casefold().startswith("proliferate"))
                issued=session.act("pilot:A",{"action_id":f"activate:{clasp.ref}:{ability.ability_id}","pay":"auto"})
                self.assertTrue(issued.ok,issued.summary)
                for _ in range(12):
                    if session.state.pending_decision.kind=="semantic.choice":
                        break
                    passed=session.act(session.pending_principals()[0],{"action_id":"pass"})
                    self.assertTrue(passed.ok,passed.summary)
                self.assertEqual("semantic.choice",session.state.pending_decision.kind)
                refs=[own.ref,artifact.ref,foreign.ref,"A","B"]
                placed=session.act("pilot:A",{"action_id":"choose","objects":refs})
                self.assertTrue(placed.ok,placed.summary)
                self.assertEqual("replacement.order",session.state.pending_decision.kind)
                self.assertEqual(1,own.counters["+1/+1"])
                self.assertEqual(1,session.state.players["A"].poison)
                session=self._placing_replacement_replay(session,reload=True)
                picked=laezel.ref if plus_first else talent.ref
                for _ in range(8):
                    decision=session.state.pending_decision
                    if decision.kind!="replacement.order":break
                    actor,=decision.actors
                    self.assertEqual("A",actor)
                    options=session.packet("pilot:A",full=True)["decision"]["ctx"]["options"]
                    choice,=(option["id"] for option in options if picked in option["id"])
                    accepted=session.act("pilot:A",{"action_id":"choose","replacement":choice})
                    self.assertTrue(accepted.ok,accepted.summary)
                self.assertNotEqual("replacement.order",session.state.pending_decision.kind)
                expected=5 if plus_first else 4
                self.assertEqual(expected,session.state.cards[own.object_id].counters["+1/+1"])
                self.assertEqual(expected,session.state.players["A"].poison)
                self.assertEqual(expected,session.state.players["A"].energy)
                self.assertEqual(3,session.state.cards[artifact.object_id].counters["charge"])
                self.assertEqual(3,session.state.cards[foreign.object_id].counters["+1/+1"])
                self.assertEqual(3,session.state.players["B"].poison)
                self._placing_replacement_replay(session)

    def test_class_offer_commit_and_sequential_stack_resolution(self):
        session = self.session(71601)
        source = self.add_class(session)
        self.prepare_priority(session)
        abilities = self.class_abilities(session.engine, source)
        level_2 = f"activate:{source.ref}:{abilities[2].ability_id}"
        level_3 = f"activate:{source.ref}:{abilities[3].ability_id}"
        self.assertIn(level_2, self.action_ids(session))
        self.assertNotIn(level_3, self.action_ids(session))
        self.assertIsNone(source.class_level)

        result = session.act("pilot:A", {"action_id": level_2})
        self.assertTrue(result.ok, result.summary)
        self.assertIsNone(source.class_level)
        self.assertEqual(1, len(session.state.stack))
        self.resolve_top(session.engine)
        self.assertEqual(2, source.class_level)

        self.prepare_priority(session)
        self.assertNotIn(level_2, self.action_ids(session))
        self.assertIn(level_3, self.action_ids(session))
        self.activate(session, source, 3)
        self.resolve_top(session.engine)
        self.assertEqual(3, source.class_level)

    def test_class_insufficient_stale_and_removed_ability_roll_back(self):
        insufficient = self.session(71602)
        source = self.add_class(insufficient)
        self.prepare_priority(insufficient, mana=0)
        abilities = self.class_abilities(insufficient.engine, source)
        action_id = f"activate:{source.ref}:{abilities[2].ability_id}"
        self.assertNotIn(action_id, self.action_ids(insufficient))

        stale = self.session(71603)
        stale_source = self.add_class(stale)
        self.prepare_priority(stale)
        stale_ability = self.class_abilities(stale.engine, stale_source)[2]
        stale_action = f"activate:{stale_source.ref}:{stale_ability.ability_id}"
        self.assertIn(stale_action, self.action_ids(stale))
        pool = dict(stale.state.players["A"].mana_pool)
        stale_source.class_level = 2
        result = stale.act("pilot:A", {"action_id": stale_action})
        self.assertFalse(result.ok)
        self.assertEqual(pool, dict(stale.state.players["A"].mana_pool))
        self.assertFalse(stale.state.stack)

        removed = self.session(71604)
        removed_source = self.add_class(removed)
        self.prepare_priority(removed)
        removed_ability = self.class_abilities(removed.engine, removed_source)[2]
        removed_action = f"activate:{removed_source.ref}:{removed_ability.ability_id}"
        program = next(
            value
            for value in removed.engine.semantics.programs_for_oracle(
                removed_source.oracle_id,
                active_zone="battlefield",
                event="activate",
            )
            if value.ability_id == f"ability:{removed_ability.ability_id}"
        )
        commit_continuous_effect(
            removed.state,
            ContinuousEffect(
                effect_id="fixture:remove-class-level-2",
                source_id="fixture:remove-class-level-2",
                layer=Layer.ABILITY,
                sublayer="6",
                timestamp=removed.engine._next_zone_timestamp(),
                operations=(
                    ContinuousOperation(
                        "remove_ability_fragment",
                        {
                            "kind": "static_component",
                            "value": StaticComponentSpec(program.key).to_dict(),
                        },
                    ),
                ),
                origin=ContinuousEffectOrigin.RESOLUTION,
                duration=ContinuousEffectDuration.UNTIL_END_OF_TURN,
                locked_objects=(
                    ContinuousObjectIdentity(
                        removed_source.object_id,
                        removed_source.logical_object_id,
                    ),
                ),
            ),
        )
        pool = dict(removed.state.players["A"].mana_pool)
        result = removed.act("pilot:A", {"action_id": removed_action})
        self.assertFalse(result.ok)
        self.assertEqual(pool, dict(removed.state.players["A"].mana_pool))
        self.assertFalse(removed.state.stack)

    def test_class_source_incarnation_counter_and_resolution_locking(self):
        countered = self.session(71605)
        source = self.add_class(countered)
        self.prepare_priority(countered)
        self.activate(countered, source, 2)
        countered.engine._counter_stack_item(countered.state.stack[-1].ref)
        self.assertIsNone(source.class_level)

        absent = self.session(71606)
        absent_source = self.add_class(absent)
        self.prepare_priority(absent)
        self.activate(absent, absent_source, 2)
        absent.engine.move_card(absent_source.object_id, "graveyard", semantic_events=True)
        self.resolve_top(absent.engine)
        self.assertIsNone(absent_source.class_level)

        returned = self.session(71607)
        returned_source = self.add_class(returned)
        self.prepare_priority(returned)
        self.activate(returned, returned_source, 2)
        old_identity = returned_source.logical_object_id
        returned.engine.move_card(returned_source.object_id, "graveyard", semantic_events=True)
        returned.engine.move_card(
            returned_source.object_id,
            "battlefield",
            controller="A",
            semantic_events=True,
        )
        self.assertNotEqual(old_identity, returned_source.logical_object_id)
        self.resolve_top(returned.engine)
        self.assertIsNone(returned_source.class_level)

        locked = self.session(71608)
        locked_source = self.add_class(locked)
        self.prepare_priority(locked)
        self.activate(locked, locked_source, 2)
        for operation in (
            ContinuousOperation("set_types", ["Enchantment"]),
            ContinuousOperation("remove_all_abilities"),
        ):
            layer = Layer.TYPE if operation.op == "set_types" else Layer.ABILITY
            commit_continuous_effect(
                locked.state,
                ContinuousEffect(
                    effect_id=f"fixture:class-resolution:{operation.op}",
                    source_id=f"fixture:class-resolution:{operation.op}",
                    layer=layer,
                    sublayer="4" if layer == Layer.TYPE else "6",
                    timestamp=locked.engine._next_zone_timestamp(),
                    operations=(operation,),
                    origin=ContinuousEffectOrigin.RESOLUTION,
                    duration=ContinuousEffectDuration.UNTIL_END_OF_TURN,
                    locked_objects=(
                        ContinuousObjectIdentity(
                            locked_source.object_id,
                            locked_source.logical_object_id,
                        ),
                    ),
                ),
            )
        self.resolve_top(locked.engine)
        self.assertEqual(2, locked_source.class_level)

    def test_class_level_gates_children_and_is_noncopiable_and_zone_scoped(self):
        session = self.session(71609)
        engine = session.engine
        source = self.add_class(session)
        self.assertEqual(["Hexproof"], engine._effective_card_data(source)["keywords"])
        source.class_level = 2
        self.assertEqual(
            ["Hexproof", "Lifelink"],
            engine._effective_card_data(source)["keywords"],
        )
        source.class_level = 3
        self.assertEqual(
            ["Hexproof", "Lifelink", "Vigilance"],
            engine._effective_card_data(source)["keywords"],
        )

        copied = next(
            card
            for card in engine.state.cards.values()
            if card.owner == "A" and card.printed_name == "Goblin Engineer"
        )
        engine.move_card(copied.object_id, "battlefield", controller="A", log=False)
        copied.annotations["copy_overrides"] = engine._copyable_characteristics(source)
        self.assertIsNone(copied.class_level)
        self.assertEqual(["Hexproof"], engine._effective_card_data(copied)["keywords"])

        engine.change_control(source.object_id, "B", reason="Class control fixture")
        self.assertEqual(3, source.class_level)
        source.phased_out = True
        self.assertEqual(3, source.class_level)
        source.phased_out = False
        engine.move_card(source.object_id, "graveyard", semantic_events=True)
        self.assertIsNone(source.class_level)

    def test_class_save_load_replay_and_four_player_projection(self):
        session = self.session(71610, players=4)
        source = self.add_class(session)
        self.prepare_priority(session)
        ability = self.class_abilities(session.engine, source)[2]
        action_id = f"activate:{source.ref}:{ability.ability_id}"
        for seat in "BCD":
            self.assertNotIn(action_id, json.dumps(session.packet(f"pilot:{seat}", full=True)))
        session.initial_checkpoint = checkpoint_envelope(session.state)
        session.commands.clear()
        session.decisions.clear()
        result = session.act("pilot:A", {"action_id": action_id})
        self.assertTrue(result.ok, result.summary)

        with tempfile.TemporaryDirectory() as temporary:
            directory = Path(temporary) / "class-lifecycle-record"
            session.save(directory)
            loaded = type(session).load(self.db, directory)
            self.assertIsNone(loaded.state.cards[source.object_id].class_level)
            self.pass_until_empty(loaded)
            loaded_source = loaded.state.cards[source.object_id]
            self.assertEqual(2, loaded_source.class_level)
            for seat in loaded.engine.seats:
                packet = loaded.packet(f"pilot:{seat}", full=True)
                self.assertIn('"class_level": 2', json.dumps(packet, sort_keys=True))
                self.assertNotIn(source.object_id, json.dumps(packet, sort_keys=True))
            expected_hash = authoritative_state_hash(loaded.state)
            loaded.save(directory)
            replay = replay_record(directory, self.db, verify=True)
        self.assertTrue(replay["ok"], replay)
        self.assertEqual(expected_hash, replay["final_state_hash"])

    def test_class_level_trigger_and_no_maximum_hand_size_complete_generic_program(self):
        session = self.session(71613)
        source = self.add_class(
            session,
            name="Generic Scholar Class",
            ref="A-scholar-class",
        )
        self.prepare_priority(session)
        hand_before = len(session.state.players["A"].zones["hand"])
        session.initial_checkpoint = checkpoint_envelope(session.state)
        session.commands.clear()
        session.decisions.clear()

        self.activate(session, source, 2)
        self.pass_until_empty(session)

        self.assertEqual(2, source.class_level)
        self.assertEqual(
            hand_before + 2,
            len(session.state.players["A"].zones["hand"]),
        )
        self.assertTrue(
            any(
                event.code == "permanent.class_level"
                and event.details.get("level") == 2
                for event in session.state.events
            )
        )
        with tempfile.TemporaryDirectory() as temporary:
            directory = Path(temporary) / "class-level-trigger-record"
            session.save(directory)
            replay = replay_record(directory, self.db, verify=True)
        self.assertTrue(replay["ok"], replay)

    def test_no_maximum_hand_size_component_removal_restores_cleanup_discard(self):
        def pending_discard(seed: int, *, remove_component: bool) -> int | None:
            session = self.session(seed)
            source = self.add_class(
                session,
                name="Generic Scholar Class",
                ref=f"A-scholar-{seed}",
            )
            engine = session.engine
            for _ in range(2):
                object_id = engine.state.players["A"].zones["library"][-1]
                engine.move_card(object_id, "hand", log=False)
            if remove_component:
                program = next(
                    value
                    for value in engine.semantics.programs_for_oracle(
                        source.oracle_id,
                        active_zone="battlefield",
                        event="characteristics.evaluate",
                    )
                    if value.provenance.get("template_id")
                    == "no-maximum-hand-size-v1"
                )
                commit_continuous_effect(
                    engine.state,
                    ContinuousEffect(
                        effect_id=f"fixture:remove-no-max:{seed}",
                        source_id=f"fixture:remove-no-max:{seed}",
                        layer=Layer.ABILITY,
                        sublayer="6",
                        timestamp=engine._next_zone_timestamp(),
                        operations=(
                            ContinuousOperation(
                                "remove_ability_fragment",
                                {
                                    "kind": "static_component",
                                    "value": StaticComponentSpec(
                                        program.key
                                    ).to_dict(),
                                },
                            ),
                        ),
                        origin=ContinuousEffectOrigin.RESOLUTION,
                        duration=ContinuousEffectDuration.UNTIL_END_OF_TURN,
                        locked_objects=(
                            ContinuousObjectIdentity(
                                source.object_id,
                                source.logical_object_id,
                            ),
                        ),
                    ),
                )
            engine.state.phase_index = TURN_STEPS.index(("ending", "cleanup"))
            engine._enter_step()
            decision = engine.state.pending_decision
            return (
                int(decision.payload_by_actor["A"]["count"])
                if decision is not None and decision.kind == "cleanup.discard"
                else None
            )

        self.assertIsNone(pending_discard(71614, remove_component=False))
        self.assertEqual(2, pending_discard(71615, remove_component=True))
        with mock.patch(
            "quorune.engine.effective_maximum_hand_size",
            return_value=None,
        ):
            with self.assertRaises(AssertionError):
                self.assertEqual(2, pending_discard(71616, remove_component=True))

    def test_class_designation_mutation_is_killed(self):
        def assert_advances(seed: int) -> None:
            session = self.session(seed)
            source = self.add_class(session)
            self.prepare_priority(session)
            self.activate(session, source, 2)
            self.resolve_top(session.engine)
            self.assertEqual(2, source.class_level)

        assert_advances(71611)
        with mock.patch(
            "quorune.effect_runtime.state_and_permissions.advance_class_level",
            return_value=None,
        ):
            with self.assertRaises(AssertionError):
                assert_advances(71612)

    def test_class_lifecycle_executes_while_replacement_residuals_stay_inert(self):
        compiled = compile_oracle_card(
            class_record(
                REPLACEMENT_CLASS_TEXT,
                name="Constructed Replacement Class",
                keywords=("Lifelink", "Vigilance"),
            ),
            capability_registry=self.capabilities,
            capability_profile="commander_review",
        )
        self.assertEqual("partial", compiled.status)
        blockers = {
            blocker
            for residual in compiled.material_residuals
            for blocker in residual.blockers
        }
        self.assertTrue(
            {
                "replacement applicability",
                "self-replacement and prevention ordering",
            }.issubset(blockers)
        )

        session = self.session(71617)
        source = self.add_class(
            session,
            name="Generic Replacement Class",
            ref="A-replacement-class",
        )
        self.prepare_priority(session)
        self.assertEqual({2, 3}, set(self.class_abilities(session.engine, source)))
        self.activate(session, source, 2)
        self.resolve_top(session.engine)
        self.assertEqual(2, source.class_level)

        target_ref = session.engine.create_token(
            "A",
            name="Generic Counter Recipient",
            characteristics={
                "type_line": "Token Creature — Test",
                "power": "1",
                "toughness": "1",
            },
        )[0]
        place_counters_on_refs(
            session.engine,
            actor="A",
            object_refs=(target_ref,),
            counter_name="+1/+1",
            amount=1,
            reason="unsupported Class replacement interaction fixture",
            source_ref=source.ref,
        )
        target = session.engine._resolve_object(
            "A", target_ref, zones={"battlefield"}
        )
        self.assertEqual(1, target.counters["+1/+1"])


class ClericClassReanimationTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from quorune.deck import DeckDefinition, DeckEntry
        from quorune.rules.capabilities import load_default_capability_registry

        cls.temporary = tempfile.TemporaryDirectory()
        folder = Path(cls.temporary.name)
        fixtures = {
            "bound-effect-program-cards.json": {"Generic Bound Commander", "Generic Bound Plains"},
            "owned-graveyard-reanimation-life-cards.json": {"Cleric Class", "Grizzly Bears"},
            "all-kind-counter-cards.json": {"Glorious Anthem"},
            "actual-life-transfer-cards.json": {"Boon Reflection"},
            "activated-self-transform-cards.json": {"Cremate"},
        }
        for filename, names in fixtures.items():
            data = json.loads((ROOT / "tests/fixtures" / filename).read_bytes())
            cards = [row for row in data["cards"] if row["name"] in names]
            assert {row["name"] for row in cards} == names, filename
            identities = {row["oracle_id"] for row in cards}
            selected = {**data, "cards": cards, "rulings": [row for row in data.get("rulings", ())
                                                           if row["oracle_id"] in identities]}
            (folder / filename).write_text(json.dumps(selected), encoding="utf-8")
        database = folder / "cleric-class-reanimation.sqlite3"
        build_fixture_database([folder / name for name in fixtures], database)
        cls.db = CardDatabase(database)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Cleric Class levels", [DeckEntry("Generic Bound Commander", 1, "commander"),
                                                        DeckEntry("Generic Bound Plains", 32)], ["Generic Bound Commander"])

    def level_offers(self, game, source):
        self.priority(game, "A")
        active = game.state.cards[source.object_id]
        ids = {f"activate:{active.ref}:{ability.ability_id}": int(ability.effect_text[-1])
               for ability in game.engine._activated_abilities(active) if ability.effect_text.startswith("Level ")}
        actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        return {ids[action["id"]]: action for action in actions if action["id"] in ids}

    def pay_level(self, game, source, level):
        offered = self.level_offers(game, source)
        self.assertEqual({level}, set(offered))
        before = game.state.cards[source.object_id].class_level
        result = game.act("pilot:A", {"action_id": offered[level]["id"], "pay": "auto"})
        self.assertTrue(result.ok, result.summary)
        self.assertEqual(before, game.state.cards[source.object_id].class_level)
        self.resolve_top(game)
        self.assertEqual(level, game.state.cards[source.object_id].class_level)

    def choose_return(self, game, card, foreign):
        self.until(game, lambda current: current.state.pending_decision is not None
                   and current.state.pending_decision.kind == "semantic.target")
        targets = game.packet("pilot:A", full=True)["decision"]["ctx"]["target_schema"]["legal_refs"]
        self.assertIn(card.ref, targets)
        self.assertNotIn(foreign.ref, targets)
        before = authoritative_state_hash(game.state)
        command = {"action_id": "choose", "targets": [card.ref]}
        self.assertFalse(game.act("pilot:B", command).ok)
        self.assertFalse(game.act("pilot:A", {**command, "targets": [foreign.ref]}).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        result = game.act("pilot:A", command)
        self.assertTrue(result.ok, result.summary)

    def setup_return(self, game, source, target, foreign):
        self.assert_closed(game, source)
        self.prepare(game, mana={"C": 7, "W": 2})
        self.checkpoint(game)
        self.pay_level(game, source, 2)
        self.assertFalse(game.state.stack)
        self.pay_level(game, source, 3)
        self.choose_return(game, target, foreign)
        trigger, = game.state.stack
        self.assertEqual((2, 3, [target.ref]),
                         (trigger.context["previous_level"], trigger.context["level"], trigger.targets))
        return trigger

    def test_class_reanimation_toughness_result_keeps_own_target_and_real_level_three(self):
        from dataclasses import replace
        from quorune.rules.reanimation_toughness_life import (
            RETURNED_TOUGHNESS_LIFE_CAPABILITY, returned_toughness_life_effect,
        )

        card = self.db.lookup("Cleric Class", fuzzy=False)
        args = {"capability_registry": self.registry, "capability_profile": "commander_review"}
        ir = compile_oracle_card(card, **args)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        trigger, = [node for node in ir.faces[0].nodes if node.span.line == 6 and node.kind == "triggered_ability"]
        self.assertEqual("permanent.class_level_changed.self", trigger.event)
        self.assertEqual((returned_toughness_life_effect(),), trigger.effects)
        self.assertEqual(("you", 1), (trigger.target_schema["owner_relation"], trigger.target_schema["count"]))
        self.assertIn(RETURNED_TOUGHNESS_LIFE_CAPABILITY, trigger.capability_dependencies)
        for before, after in (("from your graveyard", "from a graveyard"), ("toughness", "power"),
                              ("becomes level 3", "becomes level 2")):
            with self.subTest(surface=after):
                unsupported = replace(card, oracle_text=card.oracle_text.replace(before, after))
                self.assertTrue(compile_oracle_card(unsupported, **args).material_residuals)
        with mock.patch("quorune.rules.reanimation_toughness_life.returned_toughness_life_node_capabilities", return_value=()):
            self.assertTrue(compile_oracle_card(card, **args).material_residuals)

    def test_actual_paid_three_returns_and_uses_effective_toughness_before_the_life_counter(self):
        for index, (label, expected) in enumerate((("add to life gained", 8), ("multiply life gained", 7))):
            with self.subTest(first=label):
                game = self.session(6801 + index)
                source = self.add(game.engine, "Cleric Class", ref="paid-life-class")
                target = self.add(game.engine, "Grizzly Bears", zone="graveyard", ref="toughness-return-target")
                foreign = self.add(game.engine, "Grizzly Bears", seat="B", zone="graveyard", ref="foreign-return-target")
                anthem = self.add(game.engine, "Glorious Anthem", ref="battlefield-toughness-bonus")
                boon = self.add(game.engine, "Boon Reflection", ref="life-gain-multiplier")
                for card in (anthem, boon):
                    self.assert_closed(game, card)
                life = game.state.players["A"].life
                self.setup_return(game, source, target, foreign)
                decision = self.resolve(game)
                self.assertEqual(("replacement.order", ["A"]), (decision.kind, decision.actors))
                entrant = game.state.cards[target.object_id]
                self.assertEqual(("battlefield", 3, life), (entrant.zone,
                    game.engine._numeric_stat(target.object_id, "toughness"), game.state.players["A"].life))
                self.assertFalse(entrant.counters)
                incarnation = entrant.logical_object_id
                options = game.packet("pilot:A", full=True)["decision"]["ctx"]["options"]
                self.assertEqual(2, len(options))
                first, = [row for row in options if label in row["label"]]
                game = self.replay(game, load=True)
                result = game.act("pilot:A", {"action_id": "choose", "replacement": first["id"]})
                self.assertTrue(result.ok, result.summary)
                self.assertEqual(life + expected, game.state.players["A"].life)
                self.target(game, "A", [target.ref])
                self.assertIsNone(self.resolve(game))
                self.assertEqual((incarnation, 1, 4), (game.state.cards[target.object_id].logical_object_id,
                    game.state.cards[target.object_id].counters["+1/+1"], game.engine._numeric_stat(target.object_id, "toughness")))
                self.assertEqual("graveyard", game.state.cards[foreign.object_id].zone)
                self.replay(game, load=True)

    def test_actual_stale_target_and_replaced_entry_create_no_battlefield_toughness_result(self):
        from quorune.replacement.operations import SetField
        from quorune.replacement_effects import ReplacementClass, ReplacementEffect
        from quorune.semantic_runtime import zone_replacements

        for stale in (False, True):
            with self.subTest(stale=stale):
                game = self.session(6810 + stale)
                source = self.add(game.engine, "Cleric Class", ref="blocked-life-class")
                target = self.add(game.engine, "Grizzly Bears", zone="graveyard", ref="blocked-return-target")
                foreign = self.add(game.engine, "Grizzly Bears", seat="B", zone="graveyard", ref="blocked-foreign-target")
                reply = self.add(game.engine, "Cremate", seat="B", zone="hand", ref="remove-graveyard-target")
                game.state.players["B"].mana_pool["B"] = 1
                life = game.state.players["A"].life
                self.setup_return(game, source, target, foreign)
                if stale:
                    self.assert_closed(game, reply)
                    self.cast_for(game, "B", reply, [target.ref])
                    self.resolve_top(game)
                    self.assertIsNone(self.resolve(game))
                    self.assertEqual(life, game.state.players["A"].life)
                    self.assertEqual("exile", game.state.cards[target.object_id].zone)
                    self.replay(game, load=True)
                else:
                    redirect = ReplacementEffect(effect_id="test:class-return-redirect", source_id="test:entry-replacement",
                        event_kind="zone.change", replacement_class=ReplacementClass.OTHER,
                        conditions={"object_ref": {"eq": target.ref}, "origin": {"eq": "graveyard"},
                                    "destination": {"eq": "battlefield"}}, operations=(SetField("destination", "exile"),))
                    collect = zone_replacements.collect_zone_change_replacement_effects

                    def with_redirect(host, **kwargs):
                        return (*collect(host, **kwargs), redirect)

                    with mock.patch.object(zone_replacements, "collect_zone_change_replacement_effects", with_redirect):
                        self.assertIsNone(self.resolve(game))
                        self.assertEqual(life, game.state.players["A"].life)
                        self.assertEqual("exile", game.state.cards[target.object_id].zone)
                        self.replay(game, load=True)


class ArtistsTalentDamageTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        path = Path(cls.temporary.name) / "artists-talent.sqlite3"
        fixtures = ROOT / "tests/fixtures"
        build_fixture_database(
            [fixtures / "bound-effect-program-cards.json", fixtures / "artists-talent-cards.json"], path,
        )
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition(
            "Class damage replacement",
            [DeckEntry("Generic Bound Commander", 1, "commander"), DeckEntry("Generic Bound Plains", 30)],
            ["Generic Bound Commander"],
        )

    def test_exact_class_damage_descriptor_must_be_in_the_third_scope(self):
        from dataclasses import replace

        from quorune.ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
        from quorune.compiler.damage_templates import CLASS_NONCOMBAT_OPPONENT_DAMAGE_TEMPLATE, static_damage_handler

        record = self.db.lookup("Artist's Talent")
        options = {"capability_registry": self.registry, "capability_profile": "commander_review"}
        ir = compile_oracle_card(record, **options)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        face, = ir.faces
        damage_clause = record.oracle_text.splitlines()[-1]
        damage, = (node for node in face.nodes if node.event == "damage")
        self.assertEqual(CLASS_NONCOMBAT_OPPONENT_DAMAGE_TEMPLATE, damage.template_id)
        self.assertEqual((static_damage_handler(damage_clause)[1],), tuple(damage.handlers))
        self.assertIn(CURRENT_ABILITY_FRAGMENT_COVERAGE, damage.runtime_coverage)
        self.assertIn(CAPABILITY, damage.capability_dependencies)
        self.assertIn("damage.replacement.static_quantity", damage.capability_dependencies)

        level_one, loot, level_two, discount, level_three, _ = record.oracle_text.splitlines()
        for changed in (
            "\n".join((level_one, damage_clause, level_two, discount, level_three, loot)),
            "\n".join((level_one, loot, level_two, damage_clause, level_three, discount)),
            record.oracle_text.replace("noncombat damage", "combat damage"),
        ):
            with self.subTest(text=changed):
                edited = compile_oracle_card(replace(record, oracle_text=changed), **options)
                self.assertNotEqual("exact", edited.status)

    def level(self, game, talent, level):
        self.priority(game, "A")
        ability, = (ability for ability in game.engine._activated_abilities(game.state.cards[talent.object_id])
                    if ability.effect_text == f"Level {level}")
        offer = f"activate:{talent.ref}:{ability.ability_id}"
        pool = game.state.players["A"].mana_pool
        available = sum(pool.values())
        result = game.act("pilot:A", {"action_id": offer})
        self.assertTrue(result.ok, result.summary)
        self.assertEqual(available - 3, sum(game.state.players["A"].mana_pool.values()))
        self.assertEqual(level - 1, game.state.cards[talent.object_id].class_level or 1)
        self.resolve_top(game)
        self.assertEqual(level, game.state.cards[talent.object_id].class_level)

    def loot(self, game, *, card=None):
        self.assertEqual("semantic.choice", self.resolve(game).kind)
        self.assertEqual(["pilot:A"], game.pending_principals())
        result = game.act("pilot:A", {"action_id": "choose", "choice": "apply" if card else "decline"})
        self.assertTrue(result.ok, result.summary)
        if card is not None:
            self.assertEqual("semantic.choice", game.state.pending_decision.kind)
            self.assertEqual("hand", game.state.cards[card.object_id].zone)
            result = game.act("pilot:A", {"action_id": "choose", "cards": [card.ref]})
            self.assertTrue(result.ok, result.summary)

    def life_totals(self, game):
        return [game.state.players[seat].life for seat in "ABCD"]

    def test_paid_levels_preserve_loot_and_discount_with_multiplayer_and_combat_replay(self):
        game = self.session(71608700)
        talent = self.add(game.engine, "Artist's Talent", zone="hand")
        at_two = self.add(game.engine, "Flame Rift", zone="hand", ref="artist-level-two-rift")
        at_three = self.add(game.engine, "Flame Rift", zone="hand", ref="artist-level-three-rift")
        price = self.add(game.engine, "Generic Bound Plains", zone="hand", ref="artist-discard-price")
        attacker = self.add(game.engine, "Grizzly Bears")
        attacker.acquired_control_turn_count = -1
        own = self.add(game.engine, "Giant Spider", ref="artist-own-spider")
        self.add(game.engine, "Giant Spider", seat="B", ref="artist-spare-blocker")
        own_shock = self.add(game.engine, "Shock", zone="hand", ref="artist-own-shock")
        foreign_shock = self.add(game.engine, "Shock", seat="B", zone="hand", ref="artist-foreign-shock")
        self.prepare(game, mana={"R": 13})
        game.state.players["B"].mana_pool["R"] = 1
        self.checkpoint(game)

        self.assert_closed(game, talent)
        self.cast(game, "A", talent)
        self.resolve_top(game)
        self.level(game, talent, 2)
        before = self.life_totals(game)
        red = game.state.players["A"].mana_pool["R"]
        self.cast(game, "A", at_two)
        self.assertEqual(red - 1, game.state.players["A"].mana_pool["R"])
        library = len(game.state.players["A"].zones["library"])
        self.loot(game, card=price)
        self.assertEqual("graveyard", game.state.cards[price.object_id].zone)
        self.assertEqual(library - 1, len(game.state.players["A"].zones["library"]))
        self.resolve_top(game)
        self.assertEqual([life - 4 for life in before], self.life_totals(game))

        self.level(game, talent, 3)
        before = self.life_totals(game)
        red = game.state.players["A"].mana_pool["R"]
        self.cast(game, "A", at_three)
        self.assertEqual(red - 1, game.state.players["A"].mana_pool["R"])
        library = len(game.state.players["A"].zones["library"])
        self.loot(game)
        self.assertEqual(library, len(game.state.players["A"].zones["library"]))
        self.resolve_top(game)
        self.assertEqual([life - damage for life, damage in zip(before, (4, 6, 6, 6))], self.life_totals(game))

        self.cast(game, "A", own_shock, [own.ref])
        self.loot(game)
        self.resolve_top(game)
        self.assertEqual(2, game.state.cards[own.object_id].marked_damage)
        before = game.state.players["C"].life
        self.cast(game, "B", foreign_shock, ["C"])
        self.resolve_top(game)
        self.assertEqual(before - 2, game.state.players["C"].life)

        before = game.state.players["B"].life
        self.attack(game, [(attacker, "B")])
        self.until(game, lambda s: s.state.pending_decision.kind == "combat.blockers")
        result = game.act("pilot:B", {"action_id": "block", "blocks": {}})
        self.assertTrue(result.ok, result.summary)
        self.until(game, lambda s: s.state.players["B"].life < before)
        self.assertEqual(before - 2, game.state.players["B"].life)
        self.replay(game, load=True)

    def test_affected_permanent_controller_orders_prevention_and_lki_source_addition(self):
        for add_first in (False, True):
            with self.subTest(add_first=add_first):
                game = self.session(71608710 + add_first)
                talent = self.add(game.engine, "Artist's Talent")
                source = self.add(game.engine, "Mogg Fanatic", seat="B")
                game.engine.change_control(source.object_id, "A", reason="Native damage source controller fixture")
                recipient = self.add(game.engine, "Giant Spider", seat="B")
                healer = self.add(game.engine, "Samite Healer", seat="B")
                healer.acquired_control_turn_count = -1
                self.prepare(game, mana={"R": 6})
                self.checkpoint(game)
                self.level(game, talent, 2)
                self.level(game, talent, 3)

                self.priority(game, "A")
                ability, = game.engine._activated_abilities(game.state.cards[source.object_id])
                result = game.act("pilot:A", {
                    "action_id": f"activate:{source.ref}:{ability.ability_id}", "targets": [recipient.ref],
                })
                self.assertTrue(result.ok, result.summary)
                self.assertEqual("graveyard", game.state.cards[source.object_id].zone)
                self.assertEqual("B", game.state.cards[source.object_id].controller)
                self.priority(game, "B")
                ability, = game.engine._activated_abilities(game.state.cards[healer.object_id])
                result = game.act("pilot:B", {
                    "action_id": f"activate:{healer.ref}:{ability.ability_id}", "targets": [recipient.ref],
                })
                self.assertTrue(result.ok, result.summary)
                self.resolve_top(game)
                self.assertEqual("replacement.order", self.resolve(game).kind)
                self.assertEqual(["pilot:B"], game.pending_principals())
                self.assertEqual(0, game.state.cards[recipient.object_id].marked_damage)
                if add_first:
                    game = self.replay(game, load=True)
                options = game.packet("pilot:B", full=True)["decision"]["ctx"]["options"]
                additive, = (option["id"] for option in options if "replacement.damage.quantity.v2" in option["id"])
                prevention, = (option["id"] for option in options if option["id"] != additive)
                result = game.act("pilot:B", {
                    "action_id": "choose",
                    "choices": {"replacement": additive if add_first else prevention},
                })
                self.assertTrue(result.ok, result.summary)
                self.assertEqual(2 if add_first else 0, game.state.cards[recipient.object_id].marked_damage)
                self.assertEqual([], game.state.stack)
                self.replay(game, load=True)

class AlchemistsTalentTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        path = Path(cls.temporary.name) / "alchemists-talent.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures/alchemists-talent-cards.json"], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Treasure mana Class", [
            DeckEntry("Sliver Hivelord", 1, "commander"), DeckEntry("Plains", 30),
        ], ["Sliver Hivelord"])

    def levels(self, game, source, level, paid):
        self.priority(game, "A")
        abilities = game.engine._activated_abilities(game.state.cards[source.object_id])
        ability, = (ability for ability in abilities if ability.effect_text == f"Level {level}")
        command = {"action_id": f"activate:{source.ref}:{ability.ability_id}"}
        before = sum(game.state.players["A"].mana_pool.values())
        self.reject(game, "B", command)
        result = game.act("pilot:A", command)
        self.assertTrue(result.ok, result.summary)
        self.assertEqual(before - paid, sum(game.state.players["A"].mana_pool.values()))
        self.assertEqual(level - 1, game.state.cards[source.object_id].class_level or 1)
        self.resolve_top(game)
        self.assertEqual(level, game.state.cards[source.object_id].class_level)

    def reject(self, game, seat, command):
        initial = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:" + seat, command).ok)
        self.assertEqual(initial, authoritative_state_hash(game.state))

    def spend_source(self, game, source, color, *, doubled, seat="A"):
        self.priority(game, seat)
        modes = game.engine._activated_abilities(game.state.cards[source.object_id])
        choices = [ability for ability in modes if ability.mana_ability and ability.sacrifice_source]
        if doubled:
            self.assertEqual(2, len(choices))
        selected, = (ability for ability in choices
            if any(sum(mode.bundle.values()) == (2 if doubled else 1)
                for mode in game.engine._mana_modes_for_ability(seat, game.state.cards[source.object_id], ability)))
        result = game.act("pilot:" + seat, {
            "action_id": f"activate:{source.ref}:{selected.ability_id}",
            "mana_output": {color: 2 if doubled else 1},
        })
        self.assertTrue(result.ok, result.summary)
        self.assertTrue(source.object_id not in game.state.cards or game.state.cards[source.object_id].zone != "battlefield")

    def treasure(self, game, *, gold=False, seat="A"):
        from quorune.fixed_token_production import gold_token_effect, treasure_token_effect

        effect = gold_token_effect() if gold else treasure_token_effect(1)
        token, = game.engine.create_token(seat, name=effect["name"], characteristics=effect["characteristics"])
        return game.engine._resolve_object(seat, token, zones={"battlefield"})

    def private_replay(self, game, hidden, *, pool=False):
        for seat in "ABCD":
            projection = game.packet("pilot:" + seat, full=True)
            visible = json.dumps(projection)
            if seat != hidden.owner:
                self.assertNotIn(hidden.ref, visible)
                self.assertNotIn(hidden.object_id, visible)
                self.assertNotIn(hidden.printed_name, visible)
            if pool and seat != "A":
                self.assertNotIn("From Treasure", visible)
                self.assertNotIn("mana_pool_rows", visible)
        return self.replay(game, load=True)

    def cast_paid(self, game, card, *, targets=(), x=None, allocation=None):
        self.priority(game, "A")
        action = self.action(game, "A", card)
        command = {"action_id": action["id"], "pay": "auto"}
        if targets:
            command["targets"] = list(targets)
        if x is not None:
            command["x"] = x
        if allocation is not None:
            command.update(pay="manual", mana_pool_payment=allocation)
        result = game.act("pilot:A", command)
        self.assertTrue(result.ok, result.summary)

    def assert_treasure_trigger(self, game, talent, value, paid):
        from quorune.rules.spell_cast_events import SpellCastEvent

        trigger, = [item for item in game.state.stack if item.source_object_id == talent.object_id]
        cast = SpellCastEvent.from_context(trigger.context["event_context"])
        self.assertEqual((value, paid, "A", []), (cast.mana_value, cast.treasure_mana_spent, trigger.controller, trigger.targets))
        self.assertEqual(cast.stack_ref, trigger.context["stack"])
        return cast

    def test_actual_class_levels_and_paid_x_use_announced_value_after_source_departs(self):
        from quorune.rules.mana_pool_payment import PoolManaUnit

        game = self.session(71606021)
        talent = self.add(game.engine, "Alchemist's Talent", zone="hand")
        ballista = self.add(game.engine, "Walking Ballista", zone="hand")
        early = self.add(game.engine, "Lightning Bolt", zone="hand")
        inspector = self.add(game.engine, "Foundry Inspector")
        untap = self.add(game.engine, "Dramatic Reversal", zone="hand")
        remove = self.add(game.engine, "Disenchant", seat="B", zone="hand")
        hidden = self.add(game.engine, "Humble", seat="D", zone="hand", ref="hidden-class-payment")
        foreign_treasure = self.treasure(game, seat="B")
        for card in (talent, ballista, early, inspector, untap, remove):
            self.assert_closed(game, card)
        self.prepare(game, mana={"C": 11, "R": 3, "U": 2})
        game.state.players["B"].mana_pool.update(C=1)
        self.checkpoint(game)
        self.cast(game, "A", talent)
        self.resolve_top(game)
        self.resolve_top(game)
        first, second = [card for card in game.state.cards.values()
                         if card.is_token and card.zone == "battlefield" and card.controller == "A"]
        self.assertEqual(["Treasure Token", "Treasure Token"], [card.printed_name for card in (first, second)])
        self.assertTrue(first.tapped and second.tapped)
        self.levels(game, talent, 2, 2)

        self.cast_paid(game, untap, allocation={PoolManaUnit("U").key: 2})
        self.resolve_top(game)
        self.assertFalse(game.state.cards[first.object_id].tapped)
        self.spend_source(game, first, "R", doubled=True)
        self.cast_paid(game, early, targets=("B",), allocation={PoolManaUnit("R", treasure=True).key: 1})
        self.assertEqual(0, self.trigger_count(game, talent))
        self.resolve_top(game)
        self.levels(game, talent, 3, 5)

        self.assertFalse(game.state.cards[second.object_id].tapped)
        self.spend_source(game, second, "G", doubled=True)
        game = self.private_replay(game, hidden, pool=True)
        self.cast_paid(game, ballista, x=3, allocation={
            PoolManaUnit("G", treasure=True).key: 2, PoolManaUnit("C").key: 3,
        })
        cast = self.assert_treasure_trigger(game, talent, 6, 2)
        self.assertEqual(5, cast.mana_spent_total)
        self.spend_source(game, foreign_treasure, "W", doubled=False, seat="B")
        self.cast(game, "B", remove, [talent.ref])
        self.assertEqual(1, self.trigger_count(game, talent))
        self.resolve_top(game)
        self.assertEqual("graveyard", game.state.cards[talent.object_id].zone)
        before = [game.state.players[seat].life for seat in "ABCD"]
        game = self.private_replay(game, hidden)
        self.resolve_top(game)
        self.assertEqual([before[0], *(life - 6 for life in before[1:])],
                         [game.state.players[seat].life for seat in "ABCD"])
        self.resolve_top(game)
        self.assertEqual(3, game.state.cards[ballista.object_id].counters.get("+1/+1"))
        self.private_replay(game, hidden)

    def test_actual_gold_and_same_color_pool_are_distinct_and_copy_is_not_a_cast(self):
        from quorune.errors import GameRuleError
        from quorune.rules.casting import commit as casting
        from quorune.rules.mana_pool_payment import PoolManaUnit

        game = self.session(71606022)
        talent = self.add(game.engine, "Alchemist's Talent")
        talent.class_level = 3
        plain = self.add(game.engine, "Lightning Bolt", zone="hand", ref="plain-paid-bolt")
        paid = self.add(game.engine, "Lightning Bolt", zone="hand", ref="treasure-paid-bolt")
        copy_spell = self.add(game.engine, "Twincast", zone="hand")
        hidden = self.add(game.engine, "Humble", seat="D", zone="hand", ref="hidden-pool-payment")
        mountain = self.add(game.engine, "Mountain")
        treasure, gold = self.treasure(game), self.treasure(game, gold=True)
        self.prepare(game, mana={"U": 2})
        self.checkpoint(game)
        self.spend_source(game, treasure, "R", doubled=False)
        self.spend_source(game, gold, "R", doubled=False)

        ordinary, tagged = PoolManaUnit("R").key, PoolManaUnit("R", treasure=True).key
        actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        tap, = (action["id"] for action in actions if action.get("source") == mountain.ref
                and action.get("mana_ability") is True)
        tapped = game.act("pilot:A", {"action_id": tap})
        self.assertTrue(tapped.ok, tapped.summary)
        self.assertTrue(game.state.cards[mountain.object_id].tapped)
        undo = {"action_id": f"undo-mana:{mountain.ref}"}
        self.reject(game, "B", undo)
        undone = game.act("pilot:A", undo)
        self.assertTrue(undone.ok, undone.summary)
        self.assertFalse(game.state.cards[mountain.object_id].tapped)

        rows = game.packet("pilot:A", full=True)["decision"]["ctx"]["mana_pool_rows"]
        red = {row["id"]: (row["label"], row["maximum"]) for row in rows if row["color"] == "R"}
        self.assertEqual({ordinary: ("R · Ordinary", 1), tagged: ("R · From Treasure", 1)}, red)
        game = self.private_replay(game, hidden, pool=True)
        choice = self.action(game, "A", plain)
        self.reject(game, "A", {"action_id": choice["id"], "targets": ["B"], "mana_pool_payment": {tagged: 2}})
        self.cast_paid(game, plain, targets=("B",), allocation={ordinary: 1})
        self.assertEqual(0, self.trigger_count(game, talent))
        self.resolve_top(game)
        self.assertEqual(37, game.state.players["B"].life)
        action = self.action(game, "A", paid)
        command = {"action_id": action["id"], "pay": "manual", "targets": ["B"], "mana_pool_payment": {tagged: 1}}
        original_collect = casting.collect_trigger_items
        observed = []

        def reject_after_commit(host, event, context, **kwargs):
            items = original_collect(host, event, context, **kwargs)
            if event == "spell.cast" and context.get("card") == paid.ref:
                observed.append(context.get("treasure_mana_spent"))
                raise GameRuleError("Injected failure after Treasure spend")
            return items

        with mock.patch.object(casting, "collect_trigger_items", side_effect=reject_after_commit):
            self.reject(game, "A", command)
        self.assertEqual([1], observed)
        self.cast_paid(game, paid, targets=("B",), allocation={tagged: 1})
        self.assert_treasure_trigger(game, talent, 1, 1)
        self.resolve_top(game)
        self.assertEqual([40, 36, 39, 39], [game.state.players[seat].life for seat in "ABCD"])
        spell, = game.state.stack
        self.cast_paid(game, copy_spell, targets=(spell.ref,), allocation={PoolManaUnit("U").key: 2})
        self.assertEqual("semantic.choice", self.resolve(game).kind)
        selected = game.act("pilot:A", {"action_id": "choose"})
        self.assertTrue(selected.ok, selected.summary)
        self.assertEqual(["spell", "spell_copy"], [item.kind for item in game.state.stack])
        self.assertEqual(0, self.trigger_count(game, talent))
        self.resolve_top(game)
        self.resolve_top(game)
        self.assertEqual([40, 30, 39, 39], [game.state.players[seat].life for seat in "ABCD"])
        self.private_replay(game, hidden)

    def test_actual_auto_payment_uses_the_cast_allocation_and_not_fixture_names(self):
        game = self.session(71606023)
        talent = self.add(game.engine, "Alchemist's Talent")
        talent.class_level = 3
        ballista = self.add(game.engine, "Walking Ballista", zone="hand")
        source = self.treasure(game)
        self.prepare(game)
        self.checkpoint(game)
        self.cast_paid(game, ballista, x=1)
        self.assert_treasure_trigger(game, talent, 2, 2)
        self.assertTrue(source.object_id not in game.state.cards or game.state.cards[source.object_id].zone != "battlefield")
        game = self.replay(game, load=True)
        self.resolve_top(game)
        self.assertEqual([40, 38, 38, 38], [game.state.players[seat].life for seat in "ABCD"])
        self.replay(game, load=True)

    def test_original_treasure_scope_and_payment_authority_fail_closed(self):
        from dataclasses import replace
        from quorune.card_programs.binding import bind_semantic_program_runtime
        from quorune.replacement.immutable import thaw_value
        from quorune.rules.treasure_paid_cast import CAPABILITY as TREASURE_PAYMENT
        from test_controller_creature_keyword_absence import register_card

        original = self.db.lookup("Alchemist's Talent", fuzzy=False)
        options = {"capability_registry": self.registry, "capability_profile": "commander_review"}
        ir = compile_oracle_card(original, **options)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        admitted, semantics = register_card(self.db, self.registry, original.name)
        self.assertTrue(admitted["strict_capability_ready"], admitted["blockers"])
        program, = (p for p in semantics.programs_for_oracle(original.oracle_id) if p.event == "spell.cast")
        deps = [dep for dep in program.capability_dependencies if dep != TREASURE_PAYMENT]
        denied = replace(program, capability_dependencies=deps,
            capability_closure=self.registry.closure(deps, profile="commander_review").to_dict())
        bindings = lambda value: bind_semantic_program_runtime(
            value, capability_registry=self.registry, profile="commander_review",
        )
        self.assertIn("capability:undeclared_runtime_dependency:" + TREASURE_PAYMENT, bindings(denied)["blockers"])
        effect, = program.effects
        condition = thaw_value(program.event_condition)
        for changed in (replace(program, event="spell.cast_or_copy"), replace(program, target_schema={"count": 1}),
                replace(program, effects=[{**effect, "amount": 2}]),
                replace(program, event_condition={**condition, "all": [condition["all"][1]]})):
            self.assertFalse(bindings(changed)["strict"])
        reminder, entry, two, grant, three, paid = original.oracle_text.splitlines()
        for modified in (
            "\n".join((reminder, entry, two, paid, three, grant)),
            original.oracle_text.replace("from a Treasure", "from an artifact"),
            original.oracle_text.replace("spell's mana value", "spell's power"),
        ):
            self.assertNotEqual("exact", compile_oracle_card(replace(original, oracle_text=modified), **options).status)

    def test_legacy_pool_and_v3_formats_preserve_ordinary_spending(self):
        from quorune.mana_provenance import ManaProvenanceLot, add_mana, mana_provenance_lots, spend_mana
        from quorune.model import GameState
        from quorune.record_state_provenance import format_state_versions
        from quorune.rules.mana_pool_payment import PoolManaUnit, decode_pool_payment

        game = self.session(71606024)
        raw = game.state.to_dict()
        self.assertEqual(1, format_state_versions(game.state)["treasure_mana_origin_version"])
        del raw["treasure_mana_origin_version"]
        legacy = GameState.from_dict(raw)
        self.assertNotIn("treasure_mana_origin_version", legacy.to_dict())
        self.assertNotIn("treasure_mana_origin_version", format_state_versions(legacy))
        current = game.state.players["A"]
        add_mana(current, {"R": 1})
        add_mana(current, {"R": 2}, treasure=True, snow=True, retention="end_of_turn")
        lot, = mana_provenance_lots(current)
        self.assertEqual(lot, ManaProvenanceLot.from_dict(lot.to_dict()))
        for invalid in (1, False, "true"):
            with self.assertRaises(ValueError):
                ManaProvenanceLot.from_dict({**lot.to_dict(), "treasure": invalid})
        ordinary = PoolManaUnit("R")
        allocation = decode_pool_payment({ordinary.key: 1}, current)
        spent = spend_mana(current, {"R": 1}, snow_payment=None, restriction_allows=lambda *_: True,
                           spend_context=None, pool_allocation=allocation)
        self.assertEqual(((ordinary, 1),), spent.units)
        self.assertEqual((lot,), mana_provenance_lots(current))
        old_game = self.session(71606025)
        source = self.treasure(old_game)
        old_game.state.treasure_mana_origin_version = None
        self.prepare(old_game)
        self.checkpoint(old_game)
        self.spend_source(old_game, source, "R", doubled=False)
        self.assertEqual(1, old_game.state.players["A"].mana_pool["R"])
        self.assertEqual((), mana_provenance_lots(old_game.state.players["A"]))
        self.replay(old_game, load=True)

    def test_withdrawing_treasure_provenance_breaks_the_actual_payment_witness(self):
        with mock.patch("quorune.rules.casting.commit.treasure_mana_spent", return_value=None):
            with self.assertRaises((AssertionError, ValueError)):
                self.test_actual_auto_payment_uses_the_cast_allocation_and_not_fixture_names()


EQUIPPED_CLASS_PROFILE = "commander_review"
EQUIPPED_CLASS_SOURCE = "Furnace League"
EQUIPPED_CLASS_EQUIPMENT = "Copper Mallet"
EQUIPPED_CLASS_AURA = "Pilgrim's Favor"
EQUIPPED_CLASS_WORKER = "Anvil Scholar"
EQUIPPED_CLASS_ENTRY = "When this Class enters, you gain 2 life."
EQUIPPED_CLASS_LEVEL_TWO = "{0}: Level 2"
EQUIPPED_CLASS_SECOND = "You have no maximum hand size."
EQUIPPED_CLASS_LEVEL_THREE = "{0}: Level 3"
EQUIPPED_CLASS_GRANT = "During your turn, equipped creatures you control have menace and vigilance."
EQUIPPED_CLASS_LINES = (CLASS_REMINDER_TEXT, EQUIPPED_CLASS_ENTRY, EQUIPPED_CLASS_LEVEL_TWO, EQUIPPED_CLASS_SECOND, EQUIPPED_CLASS_LEVEL_THREE, EQUIPPED_CLASS_GRANT)
EQUIPPED_CLASS_BODY = "\n".join(EQUIPPED_CLASS_LINES)
EQUIPPED_CLASS_KEYWORDS = {"menace", "vigilance"}


def _equipped_class_fixture(folder):
    cards = []
    data = (
        (EQUIPPED_CLASS_SOURCE, "Enchantment — Class", "class", EQUIPPED_CLASS_BODY, []),
        (EQUIPPED_CLASS_EQUIPMENT, "Artifact — Equipment", "normal", "Equip {0}", ["Equip"]),
        (EQUIPPED_CLASS_AURA, "Enchantment — Aura", "normal", "Enchant creature", ["Enchant"]),
        (EQUIPPED_CLASS_WORKER, "Creature — Human Artificer", "normal", "", []),
    )
    for index, (name, types, layout, body, keywords) in enumerate(data, 1):
        stats = {"power": "2", "toughness": "3"} if "Creature" in types else {}
        cards.append({"oracle_id": f"6fb70f00-2e50-433a-9955-3e3384c0{index:04d}", "name": name,
                      "type_line": types, "layout": layout, "oracle_text": body, "keywords": keywords,
                      "mana_cost": "{0}", "cmc": 0, "colors": [], "color_identity": [],
                      "legalities": {"commander": "legal"}, **stats})
    text = folder / "original-class-_equipped_class_fixture.json"
    text.write_text(json.dumps({"schema_version": 1, "cards": cards, "rulings": []}, ensure_ascii=False), encoding="utf-8")
    output = folder / "original-class-_equipped_class_fixture.sqlite3"
    build_fixture_database(text, output)
    return output


def _equipped_class_controls(db, registry):
    card = fixture_card_named(db, EQUIPPED_CLASS_SOURCE)

    def compile_variant(variant):
        return compile_oracle_card(variant, capability_registry=registry, capability_profile=EQUIPPED_CLASS_PROFILE)

    ir = compile_variant(card)
    assert ir.status == "exact", ir.material_residuals
    nodes = ir.faces[0].nodes
    grant, = (node for node in nodes if node.template_id == CLASS_TURN_EQUIPPED_KEYWORDS_TEMPLATE)
    assert grant.exact and grant.span.line == 6 and grant.handlers[0]["modifier"]["add_abilities"] == ["Menace", "Vigilance"]
    assert any(node.event == "permanent.enter.self" and node.exact for node in nodes)
    assert len([node for node in nodes if node.template_id == "class-level-activation-v1"]) == 2
    old_grant_owners = ("continuous.characteristics.fixed_public_state", "continuous.ability.fixed_query_keyword_grant")
    assert set(old_grant_owners) <= set(grant.capability_dependencies)
    levels = (
        ("level_one", (*EQUIPPED_CLASS_LINES[:2], EQUIPPED_CLASS_GRANT, *EQUIPPED_CLASS_LINES[2:5], "Vigilance")),
        ("level_two", (*EQUIPPED_CLASS_LINES[:4], EQUIPPED_CLASS_GRANT, EQUIPPED_CLASS_LEVEL_THREE, "Vigilance")),
        ("malformed_class", (*EQUIPPED_CLASS_LINES[:4], EQUIPPED_CLASS_LEVEL_TWO, EQUIPPED_CLASS_GRANT)),
    )
    for name, lines in levels:
        denied = compile_variant(replace(card, oracle_text="\n".join(lines)))
        assert denied.status != "exact", name
        marked, = (node for node in denied.faces[0].nodes if node.template_id == CLASS_TURN_EQUIPPED_KEYWORDS_TEMPLATE)
        assert not marked.exact and not marked.handlers, (name, marked)
    no_context = compile_variant(replace(card, layout="normal", oracle_text=EQUIPPED_CLASS_GRANT))
    assert no_context.status != "exact", no_context
    preserved = compile_variant(replace(card, layout="normal", type_line="Enchantment", oracle_text=EQUIPPED_CLASS_GRANT))
    assert preserved.status == "exact" and all(node.template_id != CLASS_TURN_EQUIPPED_KEYWORDS_TEMPLATE
                                               for node in preserved.faces[0].nodes)


def _equipped_class_setup(db, registry):
    semantic = SemanticRegistry(include_builtin_packs=False)
    register_generated_programs(
        db, semantic, tuple(fixture_card_named(db, name) for name in (EQUIPPED_CLASS_SOURCE, EQUIPPED_CLASS_EQUIPMENT, EQUIPPED_CLASS_AURA, EQUIPPED_CLASS_WORKER)), capability_registry=registry,
        capability_profile=EQUIPPED_CLASS_PROFILE, trust_level="provisional", promote_exact_runtime_handlers=True,
        promote_exact_trigger_programs=True, promote_exact_effect_programs=True, promote_exact_capability_declarations=True,
    )
    players = {seat: PlayerState(seat, seat) for seat in "ABC"}
    rows = (
        ("class", "R1", EQUIPPED_CLASS_SOURCE, "A", "hand"),
        ("tool", "R2", EQUIPPED_CLASS_EQUIPMENT, "A", "battlefield"),
        ("equipped", "R3", EQUIPPED_CLASS_WORKER, "A", "battlefield"),
        ("plain", "R4", EQUIPPED_CLASS_WORKER, "A", "battlefield"),
        ("aura", "R5", EQUIPPED_CLASS_AURA, "A", "battlefield"),
        ("aura_only", "R6", EQUIPPED_CLASS_WORKER, "A", "battlefield"),
        ("foreign_tool", "R7", EQUIPPED_CLASS_EQUIPMENT, "B", "battlefield"),
        ("foreign", "R8", EQUIPPED_CLASS_WORKER, "B", "battlefield"),
    )
    cards = {}
    for oid, ref, name, seat, zone in rows:
        record = fixture_card_named(db, name)
        cards[oid] = CardInstance(oid, ref, record.oracle_id, name, seat, seat, zone)
        players[seat].zones[zone].append(oid)
    for subject, target in (("tool", "equipped"), ("aura", "aura_only"), ("foreign_tool", "foreign")):
        attach_objects(cards, cards[subject], cards[target], source_timestamp=0, players=players)
    state = GameState(
        game_id="original-level-three-equipment-live-grant",
        config=GameConfig(auto_draw=False, auto_pass_empty_priority=False, semantic_policy="trusted_only",
                          review_profile=EQUIPPED_CLASS_PROFILE),
        players=players, cards=cards, deck_names={}, commander_oracle_ids={}, turn_order=list(players),
        current_turn=TurnEntry("original-turn", "A", False), active_player="A", last_normal_turn_player="A",
        turn_sequence=1, started=True, phase="precombat_main", step="main",
        phase_index=TURN_STEPS.index(("precombat_main", "main")),
    )
    engine = CommanderEngine(db, state, semantic)
    source_program, = (row for row in semantic.programs_for_oracle(cards["class"].oracle_id)
                       if row.provenance.get("template_id") == CLASS_TURN_EQUIPPED_KEYWORDS_TEMPLATE)
    binding = bind_semantic_program_runtime(source_program, capability_registry=registry, profile=EQUIPPED_CLASS_PROFILE)
    assert binding["strict"] and engine.semantic_program_is_current_trusted(source_program), binding
    engine._grant_priority("A")
    engine.pump()
    return CommanderSession(db, engine, StateProjector(db, state), initial_checkpoint=checkpoint_envelope(state))


def _equipped_class_act(game, seat, command):
    result = game.act(f"pilot:{seat}", command)
    assert result.ok, result.summary


def _equipped_class_advance(game, reached):
    for _ in range(56):
        if reached(game.state):
            return
        pending = game.state.pending_decision
        principal, = game.pending_principals()
        seat = principal.rsplit(":", 1)[-1]
        if pending.kind == "combat.attackers":
            _equipped_class_act(game, seat, {"action_id": "attack", "attackers": {}})
        else:
            assert pending.kind == "priority", pending.kind
            _equipped_class_act(game, seat, {"action_id": "pass"})
    raise AssertionError("The ordinary pending boundary was not reached")


def _equipped_class_offered(game, source, effect_text):
    card = game.state.cards[source]
    ability, = (ability for ability in game.engine._activated_abilities(card) if ability.effect_text == effect_text)
    return f"activate:{card.ref}:{ability.ability_id}"


def _equipped_class_matches(game):
    return {oid for oid in ("equipped", "plain", "aura_only", "foreign")
            if EQUIPPED_CLASS_KEYWORDS <= {key.casefold() for key in game.engine._effective_card_data(oid)["keywords"]}}


def _equipped_class_run_native(db, registry, folder):
    game = _equipped_class_setup(db, registry)
    _equipped_class_act(game, "A", {"action_id": "cast:R1", "pay": "auto"})
    _equipped_class_advance(game, lambda state: not state.stack and not state.pending_trigger_batches)
    assert game.state.cards["class"].class_level in {None, 1} and game.state.players["A"].life == 42
    assert _equipped_class_matches(game) == set()
    _equipped_class_act(game, "A", {"action_id": _equipped_class_offered(game, "class", "Level 2"), "pay": "auto"})
    _equipped_class_advance(game, lambda state: not state.stack)
    assert game.state.cards["class"].class_level == 2 and _equipped_class_matches(game) == set()
    _equipped_class_act(game, "A", {"action_id": _equipped_class_offered(game, "class", "Level 3"), "pay": "auto"})
    pending = folder / "level-three-pending"
    before = authoritative_state_hash(game.state)
    game.save(pending, include_review=False)
    game = CommanderSession.load(db, pending, verify_rules=True)
    assert authoritative_state_hash(game.state) == before and _equipped_class_matches(game) == set()
    _equipped_class_advance(game, lambda state: not state.stack)
    assert game.state.cards["class"].class_level == 3 and _equipped_class_matches(game) == {"equipped"}
    for viewer in "ABC":
        packet = json.dumps(game.packet(f"pilot:{viewer}", full=True), sort_keys=True)
        assert '"class_level": 3' in packet
        assert game.state.cards["class"].logical_object_id not in packet


    tool = game.state.cards["tool"]
    ability, = (ability for ability in game.engine._activated_abilities(tool)
                if ability.effect_text.casefold().startswith("attach "))
    _equipped_class_act(game, "A", {"action_id": f"activate:{tool.ref}:{ability.ability_id}", "pay": "auto", "targets": ["R4"]})
    _equipped_class_advance(game, lambda state: not state.stack)
    assert game.state.cards["tool"].attached_to == "plain" and _equipped_class_matches(game) == {"plain"}
    _equipped_class_advance(game, lambda state: state.active_player == "B" and state.step == "upkeep")
    assert game.state.cards["class"].class_level == 3 and _equipped_class_matches(game) == set()

    complete = folder / "match"
    game.save(complete, include_review=False)
    replay = replay_record(complete, db, verify=True)
    assert replay["ok"] and replay["final_state_hash"] == authoritative_state_hash(game.state), replay
    return {"replay": replay, "recipient_after_equip": "plain", "other_turn_recipients": []}

class EquippedClassLevelThreeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        isolated = tempfile.TemporaryDirectory()
        cls.addClassCleanup(isolated.cleanup)
        cls.output = Path(isolated.name)
        cls.db = CardDatabase(_equipped_class_fixture(cls.output))
        cls.addClassCleanup(cls.db.close)
        cls.registry = load_default_capability_registry()

    def test_class_equipped_keyword_grant_is_only_admitted_at_level_three(self):
        _equipped_class_controls(self.db, self.registry)

    def test_class_equipped_grant_rechecks_turn_attachment_and_controller_and_replays(self):
        with _capability_validation_snapshot():
            result = _equipped_class_run_native(self.db, self.registry, self.output)["replay"]
        self.assertTrue(result["ok"])
        self.assertEqual(37, result["commands"])
        self.assertEqual("a06835320dbed37829c073de4629519fc20c056787d65e370256ec2283e89ce7",
                         result["final_state_hash"])


if __name__ == "__main__":
    unittest.main()
