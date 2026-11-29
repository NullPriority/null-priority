from __future__ import annotations

from copy import deepcopy
import json
from pathlib import Path
import tempfile
import unittest
from unittest import mock

from common import ROOT, keep_all, make_session
from inherited_composition_fixture import InheritedNativeFixture
from quorune.ability_fragments import StaticComponentSpec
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
from quorune.deck import DeckDefinition, DeckEntry, DeckLoader
from quorune.engine import TURN_STEPS
from quorune.model import CardInstance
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
        loader = DeckLoader(cls.db)
        cls.mishra = loader.load(
            ROOT / "examples" / "mishra-eminent-one.txt",
            commander="Mishra, Eminent One",
            deck_name="Mishra",
        )
        cls.zimone = loader.load(
            ROOT / "examples" / "zimone-and-dina.txt",
            commander="Zimone and Dina",
            deck_name="Zimone",
        )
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

if __name__ == "__main__":
    unittest.main()
