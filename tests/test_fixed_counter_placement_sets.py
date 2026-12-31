from __future__ import annotations
import scenario_protocol_fixture as scenario
from quorune.rules.capabilities import read_capability_registry_document

from dataclasses import replace
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from common import ROOT, load_fixture_decks, add_fixture_permanent, pass_fixture_stack
from test_fixed_combat_entry_keyword_lifecycles import entry_fixtures, entry_game, ENTRY_ABILITIES
from quorune.affected_permanents import (
    AffectedPermanentSetSpec,
    PermanentControllerRelation,
)
from quorune.carddb import CardDatabase
from quorune.compiler.counter_placement_templates import (
    FixedCounterPlacementSetTemplate,
    fixed_counter_placement_set_effect_template,
)
from quorune.counter_placement_sets import (
    CounterPlacementSetError,
    snapshot_counter_placement_set,
)
from quorune.errors import GameRuleError
from quorune.model import CardInstance, StackItem
from quorune.object_predicate import (
    ObjectQuerySpec,
    PermanentStatePredicateSpec,
)
from quorune.object_query import ObjectQueryResult
from quorune.oracle_ir import compile_oracle_card
from quorune.projection import StateProjector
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
from quorune.semantic_runtime import (
    PlaceCountersOnSetIntent,
    ReadOnlyHandlerContext,
    ReadOnlyRulesQuery,
)
from quorune.semantic_runtime.context import SemanticNodeError
from quorune.semantic_runtime.counter_placement_handlers import (
    FixedCounterPlacementSetHandler,
)
from quorune.semantic_runtime.executor import execute_intent_plan
from quorune.semantics import SemanticProgram
from scripts.build_test_database import build_fixture_database
from fixture_db_support import build_fixture_card_database
from native_database_fixture import native_database_teardown
from common import assert_saved_fixture_replay
from tests.engine_card_fixture_support import make_object_query_row
from stack_item_support import make_rules_fixture_session
from engine_advance_support import (
    enter_main_grant_and_reset_checkpoint,
    reset_session_checkpoint_and_logs,
    set_phase_step,
)


REGISTRY_PATH = ROOT / "quorune" / "rules" / "capability-registry.json"


def _projected_string_values(value: object) -> set[str]:
    if isinstance(value, str):
        return {value}
    if isinstance(value, dict):
        return {
            item
            for child in value.values()
            for item in _projected_string_values(child)
        }
    if isinstance(value, (list, tuple)):
        return {
            item for child in value for item in _projected_string_values(child)
        }
    return set()


def focused_card_database(directory: str) -> CardDatabase:
    return build_fixture_card_database(directory, "fixed-counter-placement-sets.sqlite3", ('scryfall-exact-lists.json', 'counter-replacement-cards.json', *entry_fixtures(directory)))


class _SnapshotQuery:
    def __init__(self, rows: tuple[ObjectQueryResult, ...]):
        self.rows = rows

    def affected_permanent_active_seats(self) -> tuple[str, ...]:
        return ("A", "B", "C", "D")

    def affected_permanent_apnap_order(self) -> tuple[str, ...]:
        return ("C", "D", "A", "B")

    def affected_permanent_object_rows(
        self, actor: str
    ) -> tuple[ObjectQueryResult, ...]:
        if actor != "A":
            raise AssertionError("Unexpected actor")
        return self.rows


def _row(
    ref: str,
    *,
    controller: str,
    types: tuple[str, ...] = ("creature",),
    subtypes: tuple[str, ...] = (),
    token: bool = False,
    phased_out: bool = False,
    counters: dict[str, int] | None = None,
    entered_this_turn: bool = False,
) -> ObjectQueryResult:
    return make_object_query_row(
        ref,
        owner=controller,
        controller=controller,
        types=types,
        subtypes=subtypes,
        token=token,
        phased_out=phased_out,
        counters=counters or {},
        entered_this_turn=entered_this_turn,
    )


class FixedCounterPlacementSetModelTests(unittest.TestCase):
    def test_projection_privacy_comparison_uses_exact_values(self):
        projected = {"cap": "opaque-B11-suffix", "legal_refs": ["A", "B"]}
        self.assertNotIn("B11", _projected_string_values(projected))
        projected["private_ref"] = "B11"
        self.assertIn("B11", _projected_string_values(projected))

    def test_snapshot_is_immutable_canonical_and_source_excluding(self):
        spec = AffectedPermanentSetSpec(
            query=ObjectQuerySpec(
                zones=("battlefield",),
                types_all=("creature",),
            ),
            controller_relation=PermanentControllerRelation.OPPONENTS,
            exclude_source=True,
        )
        rows = (
            _row("b-creature", controller="B"),
            _row("a-source", controller="A"),
            _row("d-creature", controller="D"),
            _row("c-creature", controller="C"),
            _row("c-land", controller="C", types=("land",)),
            _row("d-phased", controller="D", phased_out=True),
        )
        first = snapshot_counter_placement_set(
            _SnapshotQuery(rows),
            actor="A",
            spec=spec,
            source_ref="a-source",
        )
        second = snapshot_counter_placement_set(
            _SnapshotQuery(tuple(reversed(rows))),
            actor="A",
            spec=spec,
            source_ref="a-source",
        )
        self.assertEqual(first, second)
        self.assertEqual(first.fingerprint, second.fingerprint)
        self.assertEqual(
            ["c-creature", "d-creature", "b-creature"],
            [value.ref for value in first.permanents],
        )
        serialized = spec.to_dict()
        serialized["query"]["types_all"].append("artifact")
        self.assertEqual(("creature",), spec.query.types_all)

    def test_snapshot_rejects_malformed_identity_without_mutation(self):
        spec = AffectedPermanentSetSpec(
            query=ObjectQuerySpec(zones=("battlefield",))
        )
        duplicate = replace(
            _row("first", controller="B"),
            ref="second",
            object_id="object:second",
        )
        with self.assertRaises(CounterPlacementSetError):
            snapshot_counter_placement_set(
                _SnapshotQuery(
                    (_row("first", controller="B"), duplicate)
                ),
                actor="A",
                spec=spec,
            )


class FixedCounterPlacementSetCompilerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        cls.db = focused_card_database(cls.temporary.name)
        cls.base = cls.db.lookup("Sol Ring")
        cls.capabilities = load_default_capability_registry()

    tearDownClass = native_database_teardown()

    def compile(self, text: str, *, type_line: str = "Sorcery"):
        return compile_oracle_card(
            replace(
                self.base,
                name="Fixture",
                oracle_text=text,
                type_line=type_line,
                keywords=(),
                faces=(),
            ),
            capability_registry=self.capabilities,
            capability_profile="commander_review",
        )

    def test_spell_trigger_and_activated_contexts_share_fixed_counter_set_lowering(
        self,
    ):
        contexts = (
            (
                "Put a +1/+1 counter on each creature you control.",
                "Sorcery",
                "spell_ability",
                PermanentControllerRelation.ACTOR,
                ("creature",),
                (),
                False,
            ),
            (
                "When this creature enters, put a +1/+1 counter on each other Elf you control.",
                "Creature — Human",
                "triggered_ability",
                PermanentControllerRelation.ACTOR,
                (),
                ("elf",),
                True,
            ),
            (
                "{T}: Put two charge counters on each artifact creature you control.",
                "Artifact",
                "activated_ability",
                PermanentControllerRelation.ACTOR,
                ("artifact", "creature"),
                (),
                False,
            ),
            (
                "Put a -1/-1 counter on each creature target player controls.",
                "Sorcery",
                "spell_ability",
                PermanentControllerRelation.TARGET_PLAYER,
                ("creature",),
                (),
                False,
            ),
        )
        for (
            text,
            type_line,
            kind,
            relation,
            types,
            subtypes,
            exclude_source,
        ) in contexts:
            with self.subTest(text=text):
                ir = self.compile(text, type_line=type_line)
                node = next(
                    value
                    for value in ir.faces[0].nodes
                    if value.template_id
                    and value.template_id.startswith(
                        "place-fixed-counter-set-"
                    )
                )
                self.assertEqual("exact", ir.status)
                self.assertTrue(node.exact)
                self.assertEqual(kind, node.kind)
                self.assertEqual(
                    "place_counters_on_set", node.effects[0]["op"]
                )
                spec = AffectedPermanentSetSpec.from_dict(
                    node.effects[0]["set"]
                )
                self.assertEqual(relation, spec.controller_relation)
                self.assertEqual(types, spec.query.types_all)
                self.assertEqual(subtypes, spec.query.subtypes_all)
                self.assertEqual(exclude_source, spec.exclude_source)
                self.assertIn(
                    "counter.producer.fixed_permanent_set_effect",
                    node.capability_dependencies,
                )
                if relation is PermanentControllerRelation.TARGET_PLAYER:
                    self.assertIn(
                        "target.revalidate_resolution",
                        node.capability_dependencies,
                    )
                self.assertEqual(text, text[node.span.start : node.span.end])

    def test_closed_counter_set_predicates_are_typed_and_deterministic(self):
        cases = {
            "each legendary creature you control": {
                "supertypes_all": ["legendary"]
            },
            "each token creature you control": {"token": True},
            "each untapped creature you control": {"tapped": False},
            "each green creature you control": {"colors_any": ["G"]},
            "each creature you control with flying": {
                "keywords_all": ["flying"]
            },
            "each Saga you control": {"subtypes_all": ["saga"]},
            "each Equipment you control": {
                "subtypes_all": ["equipment"]
            },
        }
        for subject, expected in cases.items():
            text = f"Put a +1/+1 counter on {subject}."
            with self.subTest(text=text):
                first = fixed_counter_placement_set_effect_template(text)
                second = fixed_counter_placement_set_effect_template(text)
                self.assertIsNotNone(first)
                self.assertEqual(first, second)
                assert first is not None
                query = first.spec.query.canonical_dict()
                self.assertTrue(expected.items() <= query.items())
                self.assertEqual(first.compiled(), second.compiled())

    def test_public_state_counter_sets_are_typed_and_deterministic(self):
        cases = (
            (
                "Put a +1/+1 counter on each creature you control with a +1/+1 counter on it.",
                PermanentControllerRelation.ACTOR,
                (),
                (),
                {
                    "entered_this_turn": False,
                    "tapped": None,
                    "counter_name": "+1/+1",
                    "minimum_counter_count": 1,
                },
            ),
            (
                "Put a +1/+1 counter on each green creature that entered this turn.",
                PermanentControllerRelation.ANY,
                ("G",),
                (),
                {
                    "entered_this_turn": True,
                    "tapped": None,
                    "counter_name": None,
                    "minimum_counter_count": None,
                },
            ),
            (
                "Put a +1/+1 counter on each Frog, Rabbit, Raccoon, or Squirrel you control that entered the battlefield this turn.",
                PermanentControllerRelation.ACTOR,
                (),
                ("frog", "rabbit", "raccoon", "squirrel"),
                {
                    "entered_this_turn": True,
                    "tapped": None,
                    "counter_name": None,
                    "minimum_counter_count": None,
                },
            ),
        )
        for text, relation, colors, subtypes, expected_state in cases:
            with self.subTest(text=text):
                first = fixed_counter_placement_set_effect_template(text)
                second = fixed_counter_placement_set_effect_template(text)
                self.assertIsNotNone(first)
                self.assertEqual(first, second)
                assert first is not None
                self.assertEqual(relation, first.spec.controller_relation)
                self.assertEqual(colors, first.spec.query.colors_any)
                self.assertEqual(subtypes, first.spec.query.subtypes_any)
                assert first.spec.query.state_predicate is not None
                self.assertEqual(
                    expected_state,
                    first.spec.query.state_predicate.to_dict(),
                )
                dependencies = capability_dependencies_for_node(
                    effects=first.effects,
                    target_schema=first.target_schema,
                    mechanic_ids=first.mechanics,
                )
                self.assertIn(
                    "state_query.permanent.public_state_predicate",
                    dependencies,
                )
                ir = self.compile(text)
                self.assertEqual("exact", ir.status)
                self.assertEqual(first.compiled(), second.compiled())

        value = read_capability_registry_document(REGISTRY_PATH)
        dependency = next(
            row
            for row in value["capabilities"]
            if row["id"] == "state_query.permanent.public_state_predicate"
        )
        dependency["status"] = "blocked"
        dependency["blockers"] = ["focused dependency mutation"]
        blocked = compile_oracle_card(
            replace(
                self.base,
                name="Fixture",
                oracle_text=(
                    "Put a +1/+1 counter on each creature that entered this turn."
                ),
                type_line="Sorcery",
                keywords=(),
                faces=(),
            ),
            capability_registry=CapabilityRegistry(value),
            capability_profile="commander_review",
        )
        self.assertNotEqual("exact", blocked.status)
        self.assertTrue(blocked.material_residuals)

    def test_target_player_set_has_exact_target_schema(self):
        template = fixed_counter_placement_set_effect_template(
            "Put a -1/-1 counter on each creature target opponent controls."
        )
        self.assertIsInstance(template, FixedCounterPlacementSetTemplate)
        assert template is not None
        self.assertEqual(
            {
                "zones": ["player"],
                "categories": ["player"],
                "count": 1,
                "player_relation": "opponent",
            },
            template.target_schema,
        )

    def test_unsupported_counter_set_variants_remain_material_residuals(self):
        texts = (
            "Put X +1/+1 counters on each creature you control.",
            "Put a +1/+1 counter on each creature that attacked this turn.",
            "Put a +1/+1 counter on each face-down creature you control.",
            "Put a +1/+1 counter on each colorless creature you control.",
            "Put two time counters on each permanent with a time counter on it.",
            "Put a +1/+1 counter on each of them.",
            "Put a +1/+1 counter on each Cat and Dog you control.",
            "Put a +1/+1 counter on each creature you control and a loyalty counter on each planeswalker you control.",
        )
        for text in texts:
            with self.subTest(text=text):
                self.assertIsNone(
                    fixed_counter_placement_set_effect_template(text)
                )
                ir = self.compile(text)
                self.assertNotEqual("exact", ir.status)
                self.assertTrue(ir.material_residuals)

    def test_counter_set_shape_and_dependency_mutants_fail_closed(self):
        template = fixed_counter_placement_set_effect_template(
            "Put a +1/+1 counter on each creature you control."
        )
        self.assertIsNotNone(template)
        assert template is not None
        self.assertEqual(
            {"counter.producer.fixed_permanent_set_effect"},
            set(
                capability_dependencies_for_node(
                    effects=template.effects,
                    target_schema=template.target_schema,
                    mechanic_ids=template.mechanics,
                )
            ),
        )
        for effect in (
            {**template.effects[0], "amount": True},
            {**template.effects[0], "amount": 0},
            {**template.effects[0], "counter": ""},
            {**template.effects[0], "source": "$controller"},
            {**template.effects[0], "unknown": True},
        ):
            with self.subTest(effect=effect):
                self.assertFalse(
                    capability_dependencies_for_node(
                        effects=(effect,),
                        target_schema=None,
                        mechanic_ids=template.mechanics,
                    )
                )
        value = read_capability_registry_document(REGISTRY_PATH)
        dependency = next(
            row
            for row in value["capabilities"]
            if row["id"] == "counter.placement.quantity_replacement"
        )
        dependency["status"] = "blocked"
        dependency["blockers"] = ["test mutation"]
        ir = compile_oracle_card(
            replace(
                self.base,
                name="Fixture",
                oracle_text=(
                    "Put a +1/+1 counter on each creature you control."
                ),
                type_line="Sorcery",
                keywords=(),
                faces=(),
            ),
            capability_registry=CapabilityRegistry(value),
            capability_profile="commander_review",
        )
        self.assertNotEqual("exact", ir.status)
        self.assertTrue(ir.material_residuals)

    def test_fixed_counter_set_compiler_mutant_is_killed(self):
        def exact() -> None:
            self.assertEqual(
                "exact",
                self.compile(
                    "Put a +1/+1 counter on each creature you control."
                ).status,
            )

        exact()
        with patch(
            "quorune.compiler.counter_resolution_effect_templates."
            "fixed_counter_placement_set_effect_template",
            return_value=None,
        ):
            with self.assertRaises(AssertionError):
                exact()


class FixedCounterPlacementSetRuntimeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        cls.db = focused_card_database(cls.temporary.name)
        cls.mishra, cls.zimone = load_fixture_decks(cls.db)

    tearDownClass = native_database_teardown()

    def session(self, seed: int, *, players: int = 4):
        return make_rules_fixture_session(
            self.db, self.mishra, self.zimone, players=players, seed=seed, reset_mode="base",
        )

    def add_permanent(
        self,
        engine,
        *,
        seat: str,
        name: str,
        ref: str,
    ) -> CardInstance:
        return add_fixture_permanent(engine, self.db, seat=seat, name=name, ref=ref)

    @staticmethod
    def context(
        *,
        active: tuple[str, ...] = ("A", "B", "C", "D"),
        apnap: tuple[str, ...] = ("A", "B", "C", "D"),
    ) -> ReadOnlyHandlerContext:
        return ReadOnlyHandlerContext(
            actor="A",
            default_reason="Fixed counter-set fixture",
            query=ReadOnlyRulesQuery(
                seats=("A", "B", "C", "D"),
                active_seats=active,
                apnap_order=apnap,
            ),
        )

    @staticmethod
    def creature_set(
        relation: PermanentControllerRelation,
        *,
        target_controller: str | None = None,
        exclude_source: bool = False,
    ) -> AffectedPermanentSetSpec:
        return AffectedPermanentSetSpec(
            query=ObjectQuerySpec(
                zones=("battlefield",),
                types_all=("creature",),
            ),
            controller_relation=relation,
            target_controller=target_controller,
            exclude_source=exclude_source,
        )

    @staticmethod
    def effect(
        spec: AffectedPermanentSetSpec,
        *,
        source: str = "departed-source",
    ) -> dict[str, object]:
        return {
            "op": "place_counters_on_set",
            "source": source,
            "set": spec.to_dict(),
            "counter": "+1/+1",
            "amount": 1,
        }

    def test_heroentry_pair_doubling_and_denial(self):
        for observer, change, expected in (("Doubling Season", False, (2, 2)),
                                           ("Doubling Season", True, (2, 1)),
                                           ("Doc Samson, Super Psychiatrist", True, (2, 1)),
                                           ("Solemnity", False, (0, 0))):
            with self.subTest(observer=observer, change=change):
                game, leader, entrant = entry_game(self, observers=(("A", observer),))
                if change:
                    game.engine.change_control(entrant.object_id, "B")
                pass_fixture_stack(game)
                self.assertEqual(expected, tuple(c.counters.get("+1/+1", 0) for c in (leader, entrant)))
                self.assertTrue(ENTRY_ABILITIES <= set(game.engine._combat_keywords(entrant)))

    def test_heroentry_pair_order_and_publication(self):
        from quorune.semantic_choices import counter_intent_host

        game, leader, entrant = entry_game(self)
        observations = []
        place = counter_intent_host.place_counters_on_refs

        def observe(host, **kwargs):
            observations.append((kwargs["object_refs"], kwargs["source_ref"], kwargs["amount"],
                                 set(host._combat_keywords(entrant)), host.state.pending_decision))
            return place(host, **kwargs)

        with patch.object(counter_intent_host, "place_counters_on_refs", observe):
            pass_fixture_stack(game)
        self.assertEqual([(entrant.ref,), (leader.ref,)], [tuple(row[0]) for row in observations])
        for _, source, amount, abilities, decision in observations:
            self.assertEqual((leader.ref, 1, None), (source, amount, decision))
            self.assertTrue(ENTRY_ABILITIES <= abilities)
        self.assertEqual([entrant.ref, leader.ref], [event.details["object"] for event in game.state.events
                                                    if event.code == "counter.add"])

    def test_heroentry_pair_failure_restore(self):
        from quorune.semantic_choices import counter_intent_host

        for position in (1, 2):
            with self.subTest(position=position):
                game, leader, entrant = entry_game(self)
                scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "pass"})
                before = authoritative_state_hash(game.state), tuple(game.commands), tuple(game.decisions)
                reached = []
                place = counter_intent_host.place_counters_on_refs

                def fail(host, **kwargs):
                    reached.append(tuple(kwargs["object_refs"]))
                    if len(reached) == position:
                        self.assertTrue(ENTRY_ABILITIES <= set(host._combat_keywords(entrant)))
                        self.assertEqual(position - 1, entrant.counters.get("+1/+1", 0))
                        raise GameRuleError("Injected counter failure")
                    return place(host, **kwargs)

                with patch.object(counter_intent_host, "place_counters_on_refs", fail):
                    result = game.act("pilot:B", {"action_id": "pass"})
                self.assertEqual([(entrant.ref,), (leader.ref,)][:position], reached)
                self.assertFalse(result.ok)
                self.assertEqual(before, (authoritative_state_hash(game.state), tuple(game.commands), tuple(game.decisions[:-1])))
                self.assertFalse(game.decisions[-1]["accepted"])
                scenario.accepted_action(self, game.act, "pilot:B", {"action_id": "pass"})
                for recipient in (leader, entrant):
                    self.assertEqual({"+1/+1": 1}, game.state.cards[recipient.object_id].counters)

    def test_heroentry_pair_order_and_resume(self):
        from quorune.session import CommanderSession

        observers = (("A", "Doubling Season"), ("A", "Doc Samson, Super Psychiatrist"))
        game, leader, entrant = entry_game(self, observers=observers)
        for seat in ("A", "B"):
            scenario.accepted_action(self, game.act, f"pilot:{seat}", {"action_id": "pass"})
        self.assertEqual("replacement.order", game.state.pending_decision.kind)
        self.assertTrue(ENTRY_ABILITIES <= set(game.engine._combat_keywords(entrant)))
        self.assertFalse(leader.counters or entrant.counters)
        self.assertNotIn("replacement.order", json.dumps(game.packet("pilot:B", full=True)))
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "suspended"
            game.save(path)
            totals = set()
            for index in (0, 1):
                resumed = CommanderSession.load(self.db, path)
                for _ in (entrant, leader):
                    options = resumed.packet("pilot:A", full=True)["decision"]["ctx"]["options"]
                    self.assertEqual(2, len(options), options)
                    selected = options[index]
                    command = {"action_id": "choose", "replacement": selected["id"]}
                    before = authoritative_state_hash(resumed.state)
                    scenario.rejected_action(self, resumed.act, "pilot:B", command)
                    self.assertEqual(before, authoritative_state_hash(resumed.state))
                    scenario.accepted_action(self, resumed.act, "pilot:A", command)
                self.assertFalse(resumed.state.stack)
                results = [resumed.state.cards[card.object_id].counters for card in (entrant, leader)]
                self.assertEqual(results[0], results[1])
                totals.add(results[0]["+1/+1"])
                self.assertEqual(2, len([e for e in resumed.state.events if e.code == "counter.add"]))

            self.assertEqual({3, 4}, totals)

    def test_heroentry_pair_paid_x_isolation(self):
        from quorune.rules.counter_placement_capability_shapes import (
            entrant_source_runtime_dependencies, entrant_source_counters,
        )
        from quorune.rules.entrant_x_reflexive import entrant_x_condition

        game, _, _ = entry_game(self)
        program = game.engine.semantics.get(game.state.stack[-1].semantic_key)
        self.assertIn("counter.producer.fixed_event_object", entrant_source_runtime_dependencies(program))
        for changes in ({"event_condition": entrant_x_condition()}, {"event": "creature.enter"},
                        {"cost_schema": {"mana": "{X}"}}, {"effects": entrant_source_counters()},
                        {"effects": (*program.effects[:3], {**program.effects[3], "amount": True})}):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                entrant_source_runtime_dependencies(replace(program, **changes))

    def test_visible_creatures_publish_one_complete_counter_instruction(self):
        from quorune import counter_placement_events
        from quorune.affected_permanents import bind_creature_set

        session = self.session(12280871)
        engine = session.engine
        cards = tuple(self.add_permanent(engine, name="Scute Swarm", seat=seat, ref=f"visible-{idx}")
                      for idx, seat in enumerate(("A", "A", "A", "B")))
        spec = self.creature_set(PermanentControllerRelation.ACTOR)
        selected = frozenset((c.object_id, c.logical_object_id, c.ref) for c in cards[:2])
        narrowed = bind_creature_set(spec, selected=selected)
        plan = FixedCounterPlacementSetHandler().lower(self.effect(spec), self.context())
        intent = replace(plan.intents[0], spec=narrowed, amount=3)
        observed = []
        dispatch = counter_placement_events.dispatch_committed_counter_events

        def observe(host, prepared, results, **kwargs):
            observed.append((tuple(c.counters.get("+1/+1", 0) for c in cards),
                             frozenset(r.object_id for r in results)))
            return dispatch(host, prepared, results, **kwargs)

        with patch.object(counter_placement_events, "dispatch_committed_counter_events", observe):
            execute_intent_plan(engine, replace(plan, intents=(intent,)))
        self.assertEqual([((3, 3, 0, 0), frozenset(c.object_id for c in cards[:2]))], observed)
        self.assertEqual(2, sum(event.code == "counter.add" and event.details["placed"] == 3
                                for event in engine.state.events))

    def test_visible_creatures_reject_an_obsolete_incarnation_before_any_placement(self):
        from quorune.affected_permanents import bind_creature_set

        engine = self.session(12280872).engine
        cards = tuple(self.add_permanent(engine, name="Scute Swarm", seat="A", ref=f"stale-{i}")
                      for i in range(2))
        first, second = cards
        spec = self.creature_set(PermanentControllerRelation.ACTOR)
        selected = frozenset(((first.object_id, first.logical_object_id, first.ref),
                              (second.object_id, second.logical_object_id + "-gone", second.ref)))
        bound = bind_creature_set(spec, selected=selected)
        plan = FixedCounterPlacementSetHandler().lower(self.effect(spec), self.context())
        before = authoritative_state_hash(engine.state)
        with self.assertRaises(GameRuleError):
            execute_intent_plan(engine, replace(plan, intents=(replace(plan.intents[0], spec=bound),)))
        self.assertEqual(before, authoritative_state_hash(engine.state))

    def test_named_counter_intent_preserves_literal_and_denies_unbound_placement(self):
        from quorune.semantic_choices.intent_replacement import validate_semantic_intent_identity
        from quorune.semantic_choices.intent_replacement_identity import semantic_intent_identity

        spec = self.creature_set(PermanentControllerRelation.ACTOR)
        plan = FixedCounterPlacementSetHandler().lower(self.effect(spec), self.context())
        base = plan.intents[0]
        intent = replace(base, rules_name="Scute Swarm", amount=3)
        kind, identity = semantic_intent_identity(intent)
        self.assertEqual("Scute Swarm", identity["rules_name"])
        self.assertEqual(identity, validate_semantic_intent_identity(kind, identity))
        self.assertNotIn("rules_name", semantic_intent_identity(base)[1])
        for fields_index, fields in enumerate((dict(rules_name=" "), dict(rules_name=True), dict(amount=True),
                       dict(counter_name="charge"), dict(spec=self.creature_set(PermanentControllerRelation.ANY)))):
            with self.subTest(fields_index=fields_index), self.assertRaises(ValueError):
                replace(intent, **fields)
        engine = self.session(12280873).engine
        self.add_permanent(engine, name="Scute Swarm", seat="A", ref="named-unauthorized")
        before = authoritative_state_hash(engine.state)
        with self.assertRaises(GameRuleError):
            execute_intent_plan(engine, replace(plan, intents=(intent,)))
        self.assertEqual(before, authoritative_state_hash(engine.state))

    def test_fixed_counter_set_resolves_canonical_apnap_batch(self):
        session = self.session(12280801)
        engine = session.engine
        engine.state.active_player = "C"
        creatures = {
            seat: self.add_permanent(
                engine,
                seat=seat,
                name="Scute Swarm",
                ref=f"{seat.lower()}-set-creature",
            )
            for seat in engine.seats
        }
        self.add_permanent(
            engine,
            seat="D",
            name="Island",
            ref="d-set-land",
        )
        spec = self.creature_set(PermanentControllerRelation.OPPONENTS)
        plan = FixedCounterPlacementSetHandler().lower(
            self.effect(spec),
            self.context(apnap=("C", "D", "A", "B")),
        )
        self.assertEqual(
            (
                PlaceCountersOnSetIntent(
                    actor="A",
                    spec=spec,
                    counter_name="+1/+1",
                    amount=1,
                    reason="Fixed counter-set fixture",
                    source_ref="departed-source",
                ),
            ),
            plan.intents,
        )

        execute_intent_plan(engine, plan)

        self.assertEqual(0, creatures["A"].counters.get("+1/+1", 0))
        self.assertEqual(
            {"B": 1, "C": 1, "D": 1},
            {
                seat: creatures[seat].counters["+1/+1"]
                for seat in ("B", "C", "D")
            },
        )
        self.assertEqual(
            ["c-set-creature", "d-set-creature", "b-set-creature"],
            [
                event.details["object"]
                for event in engine.state.events
                if event.code == "counter.add"
            ][-3:],
        )

    def test_public_state_counter_set_resolves_current_membership_once(self):
        session = self.session(12280805)
        engine = session.engine
        engine.state.active_player = "C"
        self.assertGreater(engine.state.turn_sequence, 0)
        current = self.add_permanent(
            engine,
            seat="B",
            name="Scute Swarm",
            ref="current-entry-set-creature",
        )
        current.entered_battlefield_turn_sequence = engine.state.turn_sequence
        previous = self.add_permanent(
            engine,
            seat="C",
            name="Scute Swarm",
            ref="previous-entry-set-creature",
        )
        previous.entered_battlefield_turn_sequence = max(
            0, engine.state.turn_sequence - 1
        )
        template = fixed_counter_placement_set_effect_template(
            "Put a +1/+1 counter on each creature that entered this turn."
        )
        self.assertIsNotNone(template)
        assert template is not None
        plan = FixedCounterPlacementSetHandler().lower(
            self.effect(template.spec),
            self.context(apnap=("C", "D", "A", "B")),
        )
        late = self.add_permanent(
            engine,
            seat="D",
            name="Scute Swarm",
            ref="late-current-entry-set-creature",
        )
        late.entered_battlefield_turn_sequence = engine.state.turn_sequence

        execute_intent_plan(engine, plan)

        self.assertEqual(1, current.counters["+1/+1"])
        self.assertNotIn("+1/+1", previous.counters)
        self.assertEqual(1, late.counters["+1/+1"])
        self.assertEqual(
            [late.ref, current.ref],
            [
                event.details["object"]
                for event in engine.state.events
                if event.code == "counter.add"
            ][-2:],
        )

    def test_typed_counter_set_handler_rejects_malformed_effects(self):
        valid = self.effect(
            self.creature_set(PermanentControllerRelation.ACTOR)
        )
        malformed_set = dict(valid["set"])
        malformed_set["unknown"] = True
        malformed = (
            {**valid, "amount": True},
            {**valid, "amount": 0},
            {**valid, "counter": ""},
            {**valid, "source": None},
            {**valid, "unknown": True},
            {**valid, "set": malformed_set},
            {**valid, "_replacement_selections": [1]},
        )
        for effect in malformed:
            with self.subTest(effect=effect):
                with self.assertRaises(SemanticNodeError):
                    FixedCounterPlacementSetHandler().lower(
                        effect,
                        self.context(),
                    )

    def test_inactive_target_player_counter_set_rolls_back_without_mutation(
        self,
    ):
        session = self.session(12280802)
        engine = session.engine
        target = self.add_permanent(
            engine,
            seat="B",
            name="Scute Swarm",
            ref="inactive-target-creature",
        )
        spec = self.creature_set(
            PermanentControllerRelation.TARGET_PLAYER,
            target_controller="B",
        )
        plan = FixedCounterPlacementSetHandler().lower(
            self.effect(spec),
            self.context(),
        )
        engine.state.players["B"].in_game = False
        before = authoritative_state_hash(engine.state)

        with self.assertRaises(GameRuleError):
            execute_intent_plan(engine, plan)

        self.assertEqual(before, authoritative_state_hash(engine.state))
        self.assertEqual({}, target.counters)

    def test_fixed_counter_set_suspends_for_quantity_replacement(self):
        session = self.session(12280803)
        engine = session.engine
        source = self.add_permanent(
            engine,
            seat="A",
            name="Scute Swarm",
            ref="counter-set-source",
        )
        other = self.add_permanent(
            engine,
            seat="A",
            name="Scute Swarm",
            ref="counter-set-other",
        )
        other.entered_battlefield_turn_sequence = engine.state.turn_sequence
        self.add_permanent(
            engine,
            seat="A",
            name="Doubling Season",
            ref="counter-set-doubling",
        )
        self.add_permanent(
            engine,
            seat="A",
            name="Doc Samson, Super Psychiatrist",
            ref="counter-set-doc",
        )
        spec = AffectedPermanentSetSpec(
            query=ObjectQuerySpec(
                zones=("battlefield",),
                types_all=("creature",),
                state_predicate=PermanentStatePredicateSpec(
                    entered_this_turn=True
                ),
            ),
            controller_relation=PermanentControllerRelation.ACTOR,
            exclude_source=True,
        )
        program = SemanticProgram(
            key="fixture:fixed-counter-set-suspension",
            label="Fixed counter-set suspension",
            effects=[self.effect(spec, source=source.ref)],
            trust_level="provisional",
        )
        engine.semantics.put(program)
        item = StackItem(
            stack_id="fixed-counter-set-suspension",
            ref="S-fixed-counter-set-suspension",
            kind="triggered_ability",
            controller="A",
            label=program.label,
            semantic_key=program.key,
            source_object_id=source.object_id,
            visibility=list(engine.seats),
        )
        engine.state.stack.append(item)

        engine._continue_resolution(
            stack_ref=item.ref,
            effects=[dict(value) for value in program.effects],
            destination=None,
            note="",
        )

        self.assertEqual("replacement.order", engine.state.pending_decision.kind)
        self.assertTrue(
            all(
                "+1/+1" not in card.counters
                for card in engine.state.cards.values()
                if card.zone == "battlefield"
            )
        )

    def test_target_player_counter_set_is_seat_scoped_and_replays_exactly(
        self,
    ):
        session = self.session(12280804)
        engine = session.engine
        targets = (
            self.add_permanent(
                engine,
                seat="B",
                name="Scute Swarm",
                ref="b-target-set-one",
            ),
            self.add_permanent(
                engine,
                seat="B",
                name="Scute Swarm",
                ref="b-target-set-two",
            ),
        )
        other = self.add_permanent(
            engine,
            seat="C",
            name="Scute Swarm",
            ref="c-untargeted-set",
        )
        targets[0].counters["+1/+1"] = 1
        spec = AffectedPermanentSetSpec(
            query=ObjectQuerySpec(
                zones=("battlefield",),
                types_all=("creature",),
                state_predicate=PermanentStatePredicateSpec(
                    counter_name="+1/+1",
                    minimum_counter_count=1,
                ),
            ),
            controller_relation=PermanentControllerRelation.TARGET_PLAYER,
            target_controller="$target.0",
        )
        program = SemanticProgram(
            key="fixture:target-player-counter-set",
            label="Target player's creatures get counters",
            effects=[self.effect(spec, source="$source")],
            target_schema={
                "zones": ["player"],
                "categories": ["player"],
                "count": 1,
                "player_relation": "any",
            },
            trust_level="provisional",
        )
        engine.semantics.put(program)
        engine.state.stack.append(
            StackItem(
                stack_id="target-player-counter-set",
                ref="S-target-player-counter-set",
                kind="triggered_ability",
                controller="A",
                label=program.label,
                semantic_key=program.key,
                visibility=list(engine.seats),
                context={"trigger_target_selection_pending": True},
            )
        )
        set_phase_step(engine, 'A')
        self.assertTrue(engine._begin_pending_trigger_target_selection())
        projector = StateProjector(self.db, engine.state)
        decision = projector._decision("pilot:A")
        self.assertIsNotNone(decision)
        self.assertEqual("semantic.target", decision["kind"])
        for seat in ("B", "C", "D"):
            self.assertIsNone(projector._decision(f"pilot:{seat}"))
        hidden_refs = {
            engine.state.cards[object_id].ref
            for seat in ("B", "C", "D")
            for object_id in engine.state.players[seat].zones["hand"]
        }
        projected_values = _projected_string_values(decision)
        self.assertTrue(hidden_refs.isdisjoint(projected_values))
        reset_session_checkpoint_and_logs(session, engine.state, checkpoint_envelope)

        result = scenario.accepted_action(self, session.act,
            "pilot:A", {"action_id": "choose", "targets": ["B"]}
        )
        for seat in engine.seats:
            result = scenario.accepted_action(self, session.act, f"pilot:{seat}", {"action_id": "pass"})
        self.assertEqual(
            [2, 0],
            [card.counters.get("+1/+1", 0) for card in targets],
        )
        self.assertEqual(0, other.counters.get("+1/+1", 0))
        expected_hash = authoritative_state_hash(engine.state)

        replay = assert_saved_fixture_replay(self, session, "fixed-counter-set-replay")
        self.assertEqual(5, replay["commands"])
        self.assertEqual(expected_hash, replay["final_state_hash"])

    def test_venerated_teacher_level_up_counter_set_and_replay(self):
        from quorune.card_programs.adapters import compile_best_available_card_program
        from quorune.card_programs.binding import bind_card_program_runtime
        from quorune.semantics import SemanticRegistry
        from scripts.build_test_database import build_fixture_database

        fixture_cards = [
            {
                "oracle_id": "be118a2d-a27e-4174-86db-d9a2d304da2f",
                "name": "Venerated Teacher",
                "mana_cost": "{2}{U}", "cmc": 3.0,
                "type_line": "Creature — Human Wizard",
                "oracle_text": "When this creature enters, put two level counters on each creature you control with level up.",
                "power": "2", "toughness": "2", "loyalty": None, "defense": None,
                "colors": ["U"], "color_identity": ["U"], "keywords": [],
                "produced_mana": [], "layout": "normal", "legalities": {"commander": "legal"},
                "released_at": "2010-04-23",
            },
            {
                "oracle_id": "0bc2875b-3a5a-4885-86b9-16ab7330ac10",
                "name": "Student of Warfare",
                "mana_cost": "{W}", "cmc": 1.0,
                "type_line": "Creature — Human Knight",
                "oracle_text": "Level up {W} ({W}: Put a level counter on this. Level up only as a sorcery.)\nLEVEL 2-6\n3/3\nFirst strike\nLEVEL 7+\n4/4\nDouble strike",
                "power": "1", "toughness": "1", "loyalty": None, "defense": None,
                "colors": ["W"], "color_identity": ["W"], "keywords": ["First strike", "Level Up", "Double strike"],
                "produced_mana": [], "layout": "leveler", "legalities": {"commander": "legal"},
                "released_at": "2021-09-25",
            },
        ]
        with tempfile.TemporaryDirectory() as tmp:
            fixture = Path(tmp) / "venerated_teacher.json"
            fixture.write_text(json.dumps({
                "schema_version": 1, "source": "Pinned Venerated Teacher witness", "cards": fixture_cards,
            }), encoding="utf-8")
            db_path = Path(tmp) / "venerated_teacher.sqlite3"
            build_fixture_database([
                ROOT / "tests/fixtures/scryfall-exact-lists.json",
                ROOT / "tests/fixtures/bound-effect-program-cards.json",
                fixture,
            ], db_path)
            db = CardDatabase(db_path)
            try:
                registry = load_default_capability_registry()
                rec = db.lookup("Venerated Teacher", fuzzy=False)
                options = {"capability_registry": registry, "capability_profile": "commander_review"}
                ir = compile_oracle_card(rec, **options)
                self.assertEqual("exact", ir.status, ir.material_residuals)
                prog = compile_best_available_card_program(db, rec, semantic_registry=SemanticRegistry(), **options)
                bound = bind_card_program_runtime(prog, capability_registry=registry, profile="commander_review")
                self.assertTrue(bound["strict_capability_ready"], bound)
                self.assertEqual("capability_closed", bound["trust_basis"])
                # Negative: unknown keyword fails closed.
                bad = replace(rec, oracle_text=rec.oracle_text.replace("with level up", "with foobarup"))
                self.assertNotEqual("exact", compile_oracle_card(bad, **options).status)
                self.assertIsNone(fixed_counter_placement_set_effect_template(
                    "put two level counters on each creature you control with foobarup."
                ))
                template = fixed_counter_placement_set_effect_template(
                    "put two level counters on each creature you control with level up."
                )
                self.assertIsNotNone(template)
                saved_db = self.db
                try:
                    self.db = db
                    session = self.session(12280899)
                    engine = session.engine
                    student = self.add_permanent(engine, seat="A", name="Student of Warfare", ref="vt-student")
                    plain = self.add_permanent(engine, seat="A", name="Scute Swarm", ref="vt-nonleveler")
                    opp_student = self.add_permanent(engine, seat="B", name="Student of Warfare", ref="vt-opp-student")
                    sem_program = SemanticProgram(
                        key="fixture:venerated-teacher-etb",
                        label="Venerated Teacher ETB",
                        effects=[{"op": "place_counters_on_set", "counter": "level", "amount": 2,
                                  "set": template.spec.to_dict(), "source": "$source"}],
                        trust_level="provisional",
                    )
                    engine.semantics.put(sem_program)
                    engine.state.stack.append(
                        StackItem(
                            stack_id="venerated-teacher-etb",
                            ref="S-venerated-teacher-etb",
                            kind="triggered_ability",
                            controller="A",
                            label=sem_program.label,
                            semantic_key=sem_program.key,
                            visibility=list(engine.seats),
                        )
                    )
                    enter_main_grant_and_reset_checkpoint(session, 'A', checkpoint_fn=checkpoint_envelope)
                    for seat in engine.seats:
                        res = session.act(f"pilot:{seat}", {"action_id": "pass"})
                        self.assertTrue(res.ok, res.summary)
                    self.assertEqual(2, student.counters.get("level", 0))
                    self.assertEqual(0, plain.counters.get("level", 0))
                    self.assertEqual(0, opp_student.counters.get("level", 0))
                    expected_hash = authoritative_state_hash(engine.state)
                    replay_dir = Path(tmp) / "vt-replay"
                    session.save(replay_dir)
                    replay = replay_record(replay_dir, db, verify=True)
                    self.assertTrue(replay["ok"], replay)
                    self.assertEqual(4, replay["commands"])
                    self.assertEqual(expected_hash, replay["final_state_hash"])
                finally:
                    self.db = saved_db
            finally:
                db.close()


if __name__ == "__main__":
    unittest.main()
