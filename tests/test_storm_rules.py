from __future__ import annotations

from copy import deepcopy
from dataclasses import replace
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from common import ROOT, keep_all, make_session, load_fixture_decks
from quorune.carddb import CardDatabase
from quorune.compiler.ability_keyword_fragment_model import (
    AbilityKeywordFragmentLowering,
)
from quorune.compiler.program_generation import register_generated_programs
from quorune.errors import GameRuleError
from quorune.model import CardInstance, StackItem
from quorune.semantics import SemanticProgram
from quorune.oracle_ir import compile_oracle_card, generated_programs
from quorune.projection import StateProjector
from quorune.record import (
    authoritative_state_hash,
    checkpoint_envelope,
    replay_record,
)
from quorune.rules.capabilities import (
    CapabilityRegistry,
    load_default_capability_registry,
)
from quorune.storm import STORM_SEMANTIC_KEY
from quorune.selection.copy_targets import prepare_copy_targets
from quorune.selection.targeting import TargetSelectionOwnerMixin
from scripts.build_test_database import build_fixture_database


REGISTRY_PATH = ROOT / "quorune" / "rules" / "capability-registry.json"
STORM_FIXTURE = ROOT / "tests" / "fixtures" / "storm-cards.json"
PARTIAL_COPY_FIXTURE = ROOT / "tests" / "fixtures" / "partial-copy-targets-cards.json"
STORM_TEMPLATE = "storm-stack-cast-trigger-v1"


class ShuffledTopPlaySpellShapeTests(unittest.TestCase):
    body = (
        "Shuffle your library, then exile the top card of your library. "
        "Until end of turn, you may play the exiled card without paying its mana cost."
    )
    text = body + "\nStorm"

    def _record(self):
        from test_granted_skulk import record

        return replace(record(self.text, "Sorcery"), name="Tidal Almanac", keywords=("Storm",))

    def test_shuffled_top_play_spell_admits_only_the_complete_ordinary_source(self):
        from quorune.card_programs.admission import program_has_declared_complete_source_admission
        from quorune.card_programs.binding import bind_semantic_program_runtime
        from quorune.rules.impulse_access_capability_shapes import (
            SHUFFLED_TOP_FREE_PLAY_CAPABILITY, SHUFFLED_TOP_FREE_PLAY_SPELL_CAPABILITY,
            shuffled_top_free_play_effects, shuffled_top_free_play_runtime_dependencies,
        )
        from quorune.replacement.immutable import thaw_value
        from test_fixed_query_keyword_grants import _NoRulingsDatabase

        registry = load_default_capability_registry()
        options = {"capability_registry": registry, "capability_profile": "commander_review"}
        card = self._record()
        ir = compile_oracle_card(card, **options)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        self.assertEqual({"resolve", "spell.cast"}, {node.event for node in ir.faces[0].nodes})
        resolve, = (program for program in generated_programs(_NoRulingsDatabase(), card, trust_level="trusted", **options)
                    if program.event == "resolve")
        self.assertTrue(program_has_declared_complete_source_admission(resolve))
        self.assertEqual(shuffled_top_free_play_effects(), tuple(thaw_value(resolve.effects)))
        self.assertIsNone(resolve.target_schema)
        self.assertIsNone(resolve.cost_schema)
        self.assertIn(SHUFFLED_TOP_FREE_PLAY_SPELL_CAPABILITY, resolve.capability_dependencies)
        self.assertNotIn(SHUFFLED_TOP_FREE_PLAY_CAPABILITY, resolve.capability_dependencies)
        capability_dependencies = shuffled_top_free_play_runtime_dependencies(resolve)
        self.assertEqual(set(capability_dependencies), set(resolve.capability_dependencies))
        result = bind_semantic_program_runtime(resolve, capability_registry=registry, profile="commander_review")
        self.assertTrue(result["strict"], result)
        for changes in (
            {"effects": tuple(reversed(resolve.effects))},
            {"effects": resolve.effects[1:]},
            {"active_zone": "battlefield", "event": "activate"},
            {"provenance": {}},
        ):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                shuffled_top_free_play_runtime_dependencies(replace(resolve, **changes))

        undeclared = tuple(cap for cap in resolve.capability_dependencies if cap != SHUFFLED_TOP_FREE_PLAY_SPELL_CAPABILITY)
        closure = registry.closure(undeclared, profile="commander_review").to_dict()
        no_authority = replace(resolve, capability_dependencies=undeclared, capability_closure=closure,
            provenance={**resolve.provenance, "capability_closure_fingerprint": closure["fingerprint"]})
        denied = bind_semantic_program_runtime(no_authority, capability_registry=registry, profile="commander_review")
        self.assertIn("capability:undeclared_runtime_dependency:" + SHUFFLED_TOP_FREE_PLAY_SPELL_CAPABILITY,
                      denied["blockers"])
        self.assertFalse(denied["strict"])

    def test_shuffled_top_play_spell_rejects_an_extra_or_reordered_instruction(self):
        from quorune.compiler.impulse_access_templates import shuffled_top_free_play_spell_template
        from quorune.library_order_model import SHUFFLE_MECHANIC
        from quorune.rules.impulse_access_capability_shapes import (
            IMPULSE_ACCESS_MECHANIC_ID, fixed_impulse_access_node_capabilities, shuffled_top_free_play_effects,
        )

        for material in (
            self.body.replace("your library", "target player's library"),
            self.body.replace("the top card", "the top two cards"),
            self.body.replace("end of turn", "end of your next turn"),
            self.body + " Draw a card.",
        ):
            with self.subTest(material=material):
                self.assertIsNone(shuffled_top_free_play_spell_template(material))
        effects = shuffled_top_free_play_effects()
        mechanics = (SHUFFLE_MECHANIC, IMPULSE_ACCESS_MECHANIC_ID)
        for invalid, declared in (
            (tuple(reversed(effects)), mechanics),
            (effects[1:], mechanics),
            (effects, (*mechanics, "fixed-draw")),
        ):
            with self.subTest(invalid=invalid, mechanics=declared):
                self.assertEqual((), fixed_impulse_access_node_capabilities(
                    effects=invalid, target_schema=None, mechanic_ids=declared))


class ShuffledTopPlaySpellNativeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from quorune.semantics import SemanticRegistry

        cls.temporary = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.temporary.cleanup)
        folder = Path(cls.temporary.name)
        raw = folder / "synthetic-shuffle-spells.json"
        cards = (
            ("Tidal Almanac", "Sorcery", "{1}", ShuffledTopPlaySpellShapeTests.text),
            ("Dawn Bell", "Instant", "{3}", "You gain 1 life."),
            ("Evening Bell", "Instant", "{0}", "You gain 2 life."),
            ("Empty Dunes", "Basic Land — Plains", "", ""),
            ("Glass Transcript", "Instant", "{0}",
             "Copy target instant or sorcery spell. You may choose new targets for the copy."),
        )
        raw.write_text(json.dumps({
            "schema_version": 1, "fixture_kind": "public_exact-list_card_data",
            "source": "Original current-turn shuffle, exile and spell-copy witnesses", "rulings": [],
            "cards": [dict(oracle_id=f"00000000-aaaa-4000-8000-{300500 + index:012d}", name=name,
                type_line=type_line, oracle_text=oracle, mana_cost=cost, cmc=int(cost[1:-1]) if cost else 0,
                keywords=["Storm"] if name=="Tidal Almanac" else [],
                layout="normal", released_at="2026-01-01", legalities={"commander": "legal"})
                for index, (name, type_line, cost, oracle) in enumerate(cards)],
        }), encoding="utf-8")
        sqlite = folder / "synthetic-shuffle-spells.sqlite3"
        build_fixture_database(raw, sqlite)
        cls.db = CardDatabase(sqlite)
        cls.addClassCleanup(cls.db.close)
        registry = load_default_capability_registry()
        cls.semantics = SemanticRegistry(include_builtin_packs=False)
        register_generated_programs(cls.db, cls.semantics, tuple(cls.db.iter_cards()), trust_level="provisional",
            promote_exact_runtime_handlers=True, promote_exact_trigger_programs=True,
            promote_exact_effect_programs=True, promote_exact_capability_declarations=True,
            capability_registry=registry, capability_profile="commander_review")

    def _game(self, case, libraries):
        from quorune.engine import CommanderEngine, TURN_STEPS
        from quorune.model import GameConfig, GameState, PlayerState, TurnEntry
        from quorune.session import CommanderSession
        from quorune.turn_history_model import TurnHistory

        seats = ["A", "B"]
        state = GameState(game_id="original-shuffle-top-" + case,
            config=GameConfig(auto_draw=False, auto_pass_empty_priority=False),
            players={seat: PlayerState(seat, seat) for seat in seats}, cards={}, deck_names={},
            commander_oracle_ids={}, turn_order=seats, current_turn=TurnEntry("top-turn", "A", False),
            last_normal_turn_player="A", turn_sequence=1, turn_history=TurnHistory(turn_sequence=1),
            started=True, active_player="A", phase="precombat_main", step="main",
            phase_index=TURN_STEPS.index(("precombat_main", "main")))
        host = CommanderEngine(self.db, state, self.semantics)

        def add(name, ref, seat, zone):
            record = self.db.lookup(name, fuzzy=False)
            card = CardInstance(object_id=ref + "-physical", ref=ref, oracle_id=record.oracle_id,
                printed_name=record.name, owner=seat, controller=seat, zone=zone,
                zone_timestamp=host._next_zone_timestamp(), known_to=[seat] if zone == "hand" else [])
            state.cards[card.object_id] = card
            state.players[seat].zones[zone].append(card.object_id)
            return card

        add("Tidal Almanac", "almanac", "A", "hand")
        add("Evening Bell", "prior-cast", "B", "hand")
        add("Glass Transcript", "foreign-copy", "B", "hand")
        for seat, names in libraries.items():
            for index, name in enumerate(names):
                add(name, f"library-{seat}-{index}", seat, "library")
        state.players["A"].mana_pool["C"] = 1
        host._grant_priority("A")
        host.pump()
        return CommanderSession(self.db, host, StateProjector(self.db, state),
                                initial_checkpoint=checkpoint_envelope(state))

    def _act(self, game, seat, **command):
        result = game.act("pilot:" + seat, command)
        self.assertTrue(result.ok, result.summary)

    def _until(self, game, predicate):
        for _ in range(60):
            if predicate():
                return
            pending = game.state.pending_decision
            self.assertEqual("priority", pending.kind)
            self._act(game, pending.actors[0], action_id="pass")
        self.fail("Shuffle and current-turn play did not reach the expected boundary")

    def _cast(self, game, seat, ref, **fields):
        self._until(game, lambda: game.state.pending_decision.actors == [seat])
        self._act(game, seat, action_id="cast:" + ref, pay="auto", **fields)

    def _finish(self, game):
        self._until(game, lambda: not game.state.stack)

    def _rows(self, game):
        return [entry for entry in game.state.events if entry.code in {"library.shuffle", "library.impulse_access"}]

    def _assert_one_sequence(self, game):
        self.assertEqual(["library.shuffle", "library.impulse_access"], [row.code for row in self._rows(game)])

    def _permission(self, game, seat, card):
        from quorune.impulse_access import current_temporary_play_permission

        return current_temporary_play_permission(game.state, seat, card)

    def _replay(self, game, name):
        directory = Path(self.temporary.name) / name
        game.save(directory)
        replay = replay_record(directory, self.db, verify=True)
        self.assertTrue(replay["ok"], replay)
        self.assertEqual(authoritative_state_hash(game.state), replay["final_state_hash"])

    def test_shuffled_top_play_storm_retains_cast_price_and_grants_per_resolving_copy(self):
        game = self._game("two-resolutions", {"A": ["Empty Dunes", "Dawn Bell"]})
        self._cast(game, "B", "prior-cast")
        self._finish(game)
        self.assertEqual(1, game.state.players["A"].mana_pool["C"])
        self._cast(game, "A", "almanac")
        self.assertEqual(0, game.state.players["A"].mana_pool["C"])
        self._until(game, lambda: any(row.kind == "spell_copy" for row in game.state.stack))
        self._replay(game, "pending-copy")
        self._finish(game)
        rows = self._rows(game)
        self.assertEqual(["library.shuffle", "library.impulse_access"] * 2, [row.code for row in rows])
        refs = [entry.details["objects"][0] for entry in rows if entry.code == "library.impulse_access"]
        self.assertEqual({"library-A-0", "library-A-1"}, set(refs))
        cards = [card for card in game.state.cards.values() if card.ref in refs and card.zone == "exile"]
        self.assertEqual(2, len(cards))
        for card in cards:
            permission = self._permission(game, "A", card)
            self.assertEqual(("until_end_of_turn", True, True, True), (
                permission["duration"], permission["without_mana_cost"],
                permission["allow_spell"], permission["allow_land"]))
            self.assertIsNone(self._permission(game, "B", card))
        self._until(game, lambda: game.state.pending_decision.actors == ["A"])
        self._act(game, "A", action_id="play-land:library-A-0")
        self._cast(game, "A", "library-A-1", cost_option="without_mana_cost")
        self._finish(game)
        self.assertEqual(41, game.state.players["A"].life)
        self.assertTrue(all(self._permission(game, "A", card) is None for card in cards))
        self._replay(game, "two-final")

    def test_shuffled_top_play_foreign_copy_grants_its_controller_and_both_expire(self):
        game = self._game("foreign-copy", {"A": ["Dawn Bell"], "B": ["Empty Dunes"]})
        self._cast(game, "A", "almanac")
        original, = (item for item in game.state.stack if item.kind == "spell")
        self._cast(game, "B", "foreign-copy", targets=[original.ref])
        self._finish(game)
        self.assertEqual(["library.shuffle", "library.impulse_access"] * 2, [row.code for row in self._rows(game)])
        cards = {card.owner: card for card in game.state.cards.values() if card.zone == "exile"}
        self.assertEqual({"A", "B"}, set(cards))
        for seat, card in cards.items():
            self.assertIsNotNone(self._permission(game, seat, card))
            self.assertIsNone(self._permission(game, "A" if seat == "B" else "B", card))
        self._until(game, lambda: game.state.turn_sequence > 1)
        self.assertTrue(all(self._permission(game, seat, card) is None for seat, card in cards.items()))
        self._replay(game, "copy-expired")

    def test_shuffled_top_play_empty_library_and_witnessed_missing_shuffle_mutant(self):
        from quorune.zone_transitions import ZoneTransitionOwner

        empty = self._game("empty", {})
        self._cast(empty, "A", "almanac")
        self._finish(empty)
        self._assert_one_sequence(empty)
        self.assertEqual([], self._rows(empty)[-1].details["objects"])
        self._replay(empty, "empty")

        mutant = self._game("missing-shuffle", {"A": ["Dawn Bell"]})
        self._cast(mutant, "A", "almanac")
        with patch.object(ZoneTransitionOwner, "shuffle_library", autospec=True) as suppressed:
            self._finish(mutant)
        suppressed.assert_called_once()
        self.assertEqual(["library.impulse_access"], [row.code for row in self._rows(mutant)])
        with self.assertRaises(AssertionError):
            self._assert_one_sequence(mutant)


class CopyTargetModelTests(unittest.TestCase):
    def test_copy_snapshot_mutation_is_killed(self):
        import inspect
        from quorune.selection import copy_targets as owner

        self.test_copy_assignment_matrix_keeps_only_server_pinned_originals()
        source = inspect.getsource(owner.prepare_copy_targets)
        original = "snapshot = original_snapshots.get(ref)"
        self.assertEqual(1, source.count(original))
        namespace = dict(vars(owner))
        exec(source.replace(original, "snapshot = host._target_snapshot(ref)"), namespace)
        with patch(__name__ + ".prepare_copy_targets", namespace["prepare_copy_targets"]):
            with self.assertRaises(AssertionError):
                self.test_copy_assignment_matrix_keeps_only_server_pinned_originals()

    def test_copy_assignment_matrix_keeps_only_server_pinned_originals(self):
        from types import SimpleNamespace
        class Host(TargetSelectionOwnerMixin):
            state=SimpleNamespace(cards={'CURRENT':None,'OTHER':None},players={'A':None,'B':None},stack=[])
            def _target_candidate_map(self, actor, plan, *, source_ref, acting_source=None, record_optimization=True):
                return {group.group_id: ["CURRENT", "OTHER"] for group in plan.groups}

            def _target_snapshot(self, ref):
                return {"ref": ref, "object_id": ref, "zone_change_counter": 2, "owner": "B"}

            def _increment_optimization(self, actor, counter):
                pass

        host = Host()
        schema = {"zones": ["battlefield"], "categories": ["permanent"], "count": 2}
        old = {"CURRENT": {"ref": "CURRENT", "object_id": "CURRENT", "zone_change_counter": 0, "owner": "B"},
               "DEPARTED": {"ref": "DEPARTED", "object_id": "DEPARTED", "zone_change_counter": 0, "owner": "B"}}

        def prepare(value, *, originals=("CURRENT", "DEPARTED"), target_schema=schema):
            return prepare_copy_targets(host, actor="A", schema=target_schema, modes=(), source_ref=None,
                original_targets=originals, original_groups={}, original_snapshots=old, submitted=value)

        result = prepare([{ "retain": 0 }, {"ref": "OTHER"}])
        self.assertEqual(("CURRENT", "OTHER"), result.targets)
        self.assertEqual(0, result.snapshots["CURRENT"]["zone_change_counter"])
        changed = prepare([{"ref": "CURRENT"}, {"retain": 1}])
        self.assertEqual(2, changed.snapshots["CURRENT"]["zone_change_counter"])
        self.assertEqual(0, changed.snapshots["DEPARTED"]["zone_change_counter"])
        self.assertEqual(old, dict(prepare(None).snapshots))
        for malformed in (
            [{"retain": True}, {"retain": 1}], [{"retain": -1}, {"retain": 1}],
            [{"retain": 2}, {"retain": 1}], [{"retain": 0, "ref": "OTHER"}, {"retain": 1}],
            [{"retain": 0}], [{"retain": 0}, {"retain": 1}, {"ref": "OTHER"}],
            [{"retain": 0}, {"ref": "HIDDEN"}], [{"retain": 0}, {"retain": 0}],
        ):
            with self.subTest(malformed=malformed), self.assertRaises(GameRuleError):
                prepare(malformed)
        with self.assertRaisesRegex(GameRuleError, "different target snapshots"):
            prepare([{"retain": 0}, {"ref": "CURRENT"}])
        optional = {**schema, "count": 2, "up_to": 2}
        self.assertEqual((), prepare([], originals=(), target_schema=optional).targets)
        with self.assertRaisesRegex(GameRuleError, "count"):
            prepare([{"ref": "OTHER"}], originals=(), target_schema=optional)
        # Ordinary target submissions receive no retention exemption.
        with self.assertRaises(GameRuleError):
            host._validate_semantic_targets("A", None, ["CURRENT", "DEPARTED"], target_schema=schema)


def focused_card_database(directory: str) -> CardDatabase:
    database = Path(directory) / "storm.sqlite3"
    build_fixture_database(
        [
            ROOT / "tests" / "fixtures" / "scryfall-exact-lists.json",
            ROOT / "tests" / "fixtures" / "prowess-cards.json",
            STORM_FIXTURE,
            PARTIAL_COPY_FIXTURE,
        ],
        database,
    )
    return CardDatabase(database)


class StormCompilerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        cls.db = focused_card_database(cls.temporary.name)
        cls.record = cls.db.lookup("Weather the Storm")
        cls.capabilities = load_default_capability_registry()
        fixture = json.loads(STORM_FIXTURE.read_text(encoding="utf-8"))
        cls.storm_names = tuple(card["name"] for card in fixture["cards"])

    @classmethod
    def tearDownClass(cls):
        cls.db.close()
        cls.temporary.cleanup()

    def test_all_real_storm_cards_lower_typed_stack_trigger(self):
        self.assertEqual(33, len(self.storm_names))
        exact_cards = set()
        program_count = 0
        for name in self.storm_names:
            with self.subTest(card=name):
                record = self.db.lookup(name)
                ir = compile_oracle_card(
                    record,
                    capability_registry=self.capabilities,
                    capability_profile="commander_review",
                )
                nodes = [
                    node
                    for face in ir.faces
                    for node in face.nodes
                    if node.template_id == STORM_TEMPLATE
                ]
                self.assertEqual(1, len(nodes))
                node = nodes[0]
                self.assertTrue(node.exact)
                self.assertEqual("triggered_ability", node.kind)
                self.assertEqual("stack", node.active_zone)
                self.assertEqual("spell.cast", node.event)
                self.assertEqual(("typed_storm_resolution",), node.runtime_coverage)
                self.assertEqual(
                    ("trigger.keyword.storm",),
                    node.capability_dependencies,
                )
                self.assertEqual(
                    "storm",
                    record.oracle_text[node.span.start : node.span.end].casefold(),
                )
                self.assertEqual(
                    "ability.trigger.storm.v1",
                    node.handlers[0]["handler_id"],
                )
                programs = [
                    program
                    for program in generated_programs(
                        self.db,
                        record,
                        trust_level="trusted",
                        capability_registry=self.capabilities,
                        capability_profile="commander_review",
                    )
                    if program.provenance.get("template_id") == STORM_TEMPLATE
                ]
                self.assertEqual(1, len(programs))
                self.assertTrue(programs[0].capability_closure["trusted"])
                program_count += len(programs)
                if ir.status == "exact":
                    exact_cards.add(name)
                if name in {"Flusterstorm", "Hindering Touch"}:
                    payment_nodes = [value for face in ir.faces for value in face.nodes
                        if "stack.counter.controller_payment" in value.capability_dependencies]
                    self.assertEqual(1, len(payment_nodes))
                    self.assertTrue(payment_nodes[0].exact)
                    self.assertEqual("counter_unless_pay", payment_nodes[0].effects[0]["op"])
                    self.assertEqual(2, payment_nodes[0].effects[0]["schema_version"])

        self.assertEqual(33, program_count)
        self.assertEqual(
            {
                "Amphibian Downpour",
                "Astral Steel",
                "Brain Freeze",
                "Chatterstorm",
                "Dragonstorm",
                "Elemental Eruption",
                "Empty the Warrens",
                "Flusterstorm",
                "Grapeshot",
                "Ground Rift",
                "Haze of Rage",
                "Hindering Touch",
                "Hunting Pack",
                "Radstorm",
                "Reaping the Graves",
                "Scattershot",
                "Sprouting Vines",
                "Spreading Insurrection",
                "Storm of Memories",
                "Stormscale Scion",
                "Tendrils of Agony",
                "Tempest Technique",
                "Temporal Fissure",
                "Volcanic Awakening",
                "Weather the Storm",
            },
            exact_cards,
        )

    def test_multiple_storm_instances_compile_separately(self):
        record = replace(
            self.record,
            oracle_text="You gain 3 life.\nStorm, storm",
            keywords=("Storm",),
        )
        ir = compile_oracle_card(
            record,
            capability_registry=self.capabilities,
            capability_profile="commander_review",
        )
        nodes = [
            node
            for node in ir.faces[0].nodes
            if node.template_id == STORM_TEMPLATE
        ]

        self.assertEqual(2, len(nodes))
        self.assertEqual(2, len({node.node_id for node in nodes}))
        self.assertEqual(
            2,
            len({(node.span.start, node.span.end) for node in nodes}),
        )
        self.assertTrue(all(node.exact for node in nodes))

    def test_unsupported_storm_wording_remains_material_residual(self):
        for text in (
            "You gain 3 life.\nStorm 2",
            "You gain 3 life.\nStorm — if you cast this from your hand",
        ):
            with self.subTest(text=text):
                ir = compile_oracle_card(
                    replace(
                        self.record,
                        oracle_text=text,
                        keywords=("Storm",),
                    ),
                    capability_registry=self.capabilities,
                    capability_profile="commander_review",
                )
                self.assertNotEqual("exact", ir.status)
                self.assertTrue(
                    any(
                        "storm-unsupported-wording" in blocker
                        for residual in ir.material_residuals
                        for blocker in residual.blockers
                    )
                )

    def test_storm_dependency_and_compiler_mutations_fail_closed(self):
        for dependency_id in (
            "target.revalidate_resolution",
            "trigger.event.normalized_spell_cast",
            "trigger.placement.apnap",
        ):
            with self.subTest(dependency=dependency_id):
                value = json.loads(REGISTRY_PATH.read_text(encoding="utf-8"))
                dependency = next(
                    row
                    for row in value["capabilities"]
                    if row["id"] == dependency_id
                )
                dependency["status"] = "blocked"
                dependency["blockers"] = ["test mutation"]
                ir = compile_oracle_card(
                    self.record,
                    capability_registry=CapabilityRegistry(value),
                    capability_profile="commander_review",
                )
                self.assertNotEqual("exact", ir.status)
                self.assertTrue(
                    any(
                        dependency_id in blocker
                        for residual in ir.material_residuals
                        for blocker in residual.blockers
                    )
                )

        with patch(
            "quorune.compiler.storm_nodes.lower_ability_keyword_fragments",
            return_value=AbilityKeywordFragmentLowering(),
        ):
            ir = compile_oracle_card(
                self.record,
                capability_registry=self.capabilities,
                capability_profile="commander_review",
            )
        node = next(
            value
            for value in ir.faces[0].nodes
            if value.template_id == STORM_TEMPLATE
        )
        self.assertFalse(node.exact)
        self.assertFalse(node.handlers)
        self.assertTrue(
            any(
                "ability.trigger.storm.v1" in blocker
                for residual in ir.material_residuals
                for blocker in residual.blockers
            )
        )


class StormRuntimeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        cls.db = focused_card_database(cls.temporary.name)
        cls.mishra, cls.zimone = load_fixture_decks(cls.db)
        cls.capabilities = load_default_capability_registry()

    @classmethod
    def tearDownClass(cls):
        cls.db.close()
        cls.temporary.cleanup()

    def session(self, seed: int, *, players: int = 4):
        session = make_session(
            self.db,
            self.mishra,
            self.zimone,
            players=players,
            seed=seed,
        )
        keep_all(session)
        engine = session.engine
        engine.permissions.invalidate_current()
        engine.state.pending_decision = None
        engine.state.priority_player = None
        engine.state.priority_passes = []
        engine.state.pending_trigger_batches.clear()
        engine.state.stack.clear()
        session.commands.clear()
        session.decisions.clear()
        return session

    def add_card(self, engine, *, seat: str, name: str, ref: str, zone: str):
        record = self.db.lookup(name)
        public = zone in {"battlefield", "exile", "graveyard", "stack"}
        card = CardInstance(
            object_id=f"fixture:{ref}",
            ref=ref,
            oracle_id=record.oracle_id,
            printed_name=record.name,
            owner=seat,
            controller=seat,
            zone=zone,
            zone_timestamp=engine.state.event_sequence + 1,
            known_to=list(engine.seats) if public else [seat],
            revealed_to=list(engine.seats) if public else [],
        )
        engine.state.cards[card.object_id] = card
        engine.state.players[seat].zones[zone].append(card.object_id)
        return card

    def register(self, engine, *names: str) -> None:
        register_generated_programs(
            self.db,
            engine.semantics,
            tuple(self.db.lookup(name) for name in names),
            trust_level="provisional",
            capability_registry=self.capabilities,
            capability_profile=engine.state.config.review_profile,
            promote_exact_runtime_handlers=True,
            promote_exact_capability_declarations=True,
            promote_exact_effect_programs=True,
        )

    @staticmethod
    def record_prior_spell(engine, seat: str, ordinal: int) -> None:
        engine._log(
            seat,
            "stack.cast",
            f"Prior spell {ordinal}.",
            {"stack": f"prior-{ordinal}"},
        )
        engine._record_turn_history(
            "spell_cast",
            actor=seat,
            object_incarnation=f"prior:{ordinal}",
            types=("instant",),
        )

    def cast_storm(
        self,
        engine,
        name: str,
        *,
        ref: str,
        targets: list[str] | None = None,
    ) -> CardInstance:
        self.register(engine, name)
        source = self.add_card(
            engine,
            seat="A",
            name=name,
            ref=ref,
            zone="hand",
        )
        engine.state.active_player = "A"
        engine.state.phase = "precombat_main"
        engine.state.step = "main"
        engine.state.priority_player = "A"
        for symbol in ("C", "R", "G", "U", "B", "W"):
            engine.state.players["A"].mana_pool[symbol] = 20
        command = {"card": source.ref, "pay": "auto"}
        if targets is not None:
            command["targets"] = targets
        engine._cast("A", command)
        return source

    @staticmethod
    def begin_top_resolution(engine) -> None:
        engine.permissions.invalidate_current()
        engine.state.pending_decision = None
        engine.state.priority_player = None
        engine._prepare_stack_resolution()

    def resolve_without_choice(self, engine) -> None:
        self.begin_top_resolution(engine)
        self.assertIsNone(engine.state.pending_decision)

    def creature_target(self, engine, *, seat: str, name: str) -> CardInstance:
        ref = engine.create_token(
            seat,
            name=name,
            characteristics={
                "type_line": "Token Creature — Test",
                "power": "3",
                "toughness": "3",
            },
        )[0]
        return next(card for card in engine.state.cards.values() if card.ref == ref)

    def targeted_storm_choice(self, session, *, prior_spells: int = 2):
        engine = session.engine
        first = self.creature_target(engine, seat="B", name="Storm Target One")
        second = self.creature_target(engine, seat="C", name="Storm Target Two")
        for ordinal in range(prior_spells):
            self.record_prior_spell(engine, "BCD"[ordinal % 3], ordinal + 1)
        source = self.cast_storm(
            engine,
            "Grapeshot",
            ref=f"grapeshot-{engine.state.config.seed}",
            targets=[first.ref],
        )
        trigger = engine.state.stack[-1]
        self.assertEqual(STORM_SEMANTIC_KEY, trigger.semantic_key)
        self.assertEqual(prior_spells, trigger.context["copy_count"])
        self.begin_top_resolution(engine)
        self.assertEqual("semantic.storm", engine.state.pending_decision.kind)
        return source, trigger, first, second

    def test_nontargeted_storm_copies_prior_casts_without_extra_choice(self):
        session = self.session(7024001)
        engine = session.engine
        self.record_prior_spell(engine, "B", 1)
        self.record_prior_spell(engine, "C", 2)
        life_before = engine.state.players["A"].life
        self.cast_storm(
            engine,
            "Weather the Storm",
            ref="weather-storm-source",
        )
        trigger = engine.state.stack[-1]

        self.assertEqual(STORM_SEMANTIC_KEY, trigger.semantic_key)
        self.assertEqual(2, trigger.context["copy_count"])
        self.resolve_without_choice(engine)
        self.assertEqual(
            2,
            sum(item.kind == "spell_copy" for item in engine.state.stack),
        )
        while engine.state.stack:
            self.resolve_without_choice(engine)
        self.assertEqual(life_before + 9, engine.state.players["A"].life)
        self.assertEqual(3, len(engine._current_turn_history("spell_cast")))

    def test_zero_prior_spells_resolves_without_copies(self):
        session = self.session(7024002)
        engine = session.engine
        source = self.cast_storm(
            engine,
            "Weather the Storm",
            ref="zero-storm-source",
        )
        trigger = engine.state.stack[-1]
        self.assertEqual(0, trigger.context["copy_count"])

        self.resolve_without_choice(engine)

        self.assertFalse(
            any(item.kind == "spell_copy" for item in engine.state.stack)
        )
        self.assertTrue(
            any(item.card_object_id == source.object_id for item in engine.state.stack)
        )

    def test_legacy_zero_prior_spells_excludes_the_current_cast(self):
        session = self.session(7024011)
        engine = session.engine
        engine.state.turn_history = None

        self.cast_storm(
            engine,
            "Weather the Storm",
            ref="legacy-zero-storm-source",
        )
        trigger = engine.state.stack[-1]

        self.assertEqual(0, trigger.context["copy_count"])
        self.assertEqual(
            1,
            sum(
                event.code == "stack.cast"
                and event.turn_sequence == engine.state.turn_sequence
                for event in engine.state.events
            ),
        )

    def test_legacy_prior_spells_are_snapshotted_and_replay_exactly(self):
        session = self.session(7024012)
        engine = session.engine
        engine.state.turn_history = None
        self.record_prior_spell(engine, "B", 1)
        self.record_prior_spell(engine, "C", 2)

        self.cast_storm(
            engine,
            "Weather the Storm",
            ref="legacy-two-storm-source",
        )
        trigger = engine.state.stack[-1]

        self.assertEqual(2, trigger.context["copy_count"])
        self.assertEqual(
            3,
            sum(
                event.code == "stack.cast"
                and event.turn_sequence == engine.state.turn_sequence
                for event in engine.state.events
            ),
        )
        self.assertIsNone(engine.state.turn_history)

        session.initial_checkpoint = checkpoint_envelope(engine.state)
        session.commands.clear()
        session.decisions.clear()
        expected_hash = authoritative_state_hash(engine.state)
        with tempfile.TemporaryDirectory() as temporary:
            record_dir = Path(temporary) / "legacy-storm-record"
            session.save(record_dir)
            replay = replay_record(record_dir, self.db, verify=True)
        self.assertTrue(replay["ok"], replay)
        self.assertEqual(expected_hash, replay["final_state_hash"])

    def test_source_departure_does_not_erase_locked_storm_trigger(self):
        session = self.session(7024003)
        engine = session.engine
        self.record_prior_spell(engine, "B", 1)
        source = self.cast_storm(
            engine,
            "Weather the Storm",
            ref="departed-storm-source",
        )
        trigger = engine.state.stack[-1]
        source_item = next(
            item for item in engine.state.stack if item.card_object_id == source.object_id
        )
        engine._counter_stack_item(
            source_item.ref,
            reason="focused Storm source departure",
            as_rule=False,
            countered_by="B",
        )

        self.assertEqual("graveyard", source.zone)
        self.assertIn(trigger, engine.state.stack)
        self.resolve_without_choice(engine)
        copies = [item for item in engine.state.stack if item.kind == "spell_copy"]
        self.assertEqual(1, len(copies))

    def test_targeted_storm_copies_retarget_and_revalidate_independently(self):
        session = self.session(7024004)
        engine = session.engine
        _source, _trigger, first, second = self.targeted_storm_choice(session)
        result = session.act(
            "pilot:A",
            {
                "action_id": "choose",
                "copy_targets": [[first.ref], [second.ref]],
            },
        )

        self.assertTrue(result.ok, result.summary)
        copies = [item for item in engine.state.stack if item.kind == "spell_copy"]
        self.assertEqual([[first.ref], [second.ref]], [item.targets for item in copies])
        engine.move_card(
            second.object_id,
            "graveyard",
            reason="focused stale Storm copy target",
        )
        self.resolve_without_choice(engine)
        self.resolve_without_choice(engine)
        self.assertEqual(1, first.marked_damage)
        self.assertEqual(0, second.marked_damage)

    def test_storm_copy_retains_one_illegal_target_while_changing_another(self):
        """CR 707.10c exempts unchanged targets, not genuinely new targets."""
        name = "Generic Storm Twin Target Fixture"
        record = self.db.lookup(name)
        compiled = compile_oracle_card(
            record,
            capability_registry=self.capabilities,
            capability_profile="commander_review",
        )
        self.assertEqual("exact", compiled.status)
        session = self.session(70710031)
        engine = session.engine
        first = self.creature_target(engine, seat="B", name="Retained Target")
        second = self.creature_target(engine, seat="C", name="Replaced Target")
        third = self.creature_target(engine, seat="D", name="Legal New Target")
        self.record_prior_spell(engine, "B", 1)
        self.cast_storm(
            engine,
            name,
            ref="generic-storm",
            targets=[first.ref, second.ref],
        )
        source_spell = engine.state.stack[0]
        program = engine.semantics.get(source_spell.semantic_key)
        self.assertEqual("trusted", program.trust_level)
        self.assertTrue(program.capability_closure["trusted"])
        engine.move_card(first.object_id, "exile", reason="focused departure")
        self.begin_top_resolution(engine)
        self.assertEqual("semantic.storm", engine.state.pending_decision.kind)
        decision = engine.state.pending_decision
        decision.responses["A"] = {"copy_targets": [[first.ref, third.ref]]}
        context = engine._storm_completion_context(decision)
        copies = engine._build_storm_copies(context)
        self.assertEqual(1, len(copies))
        self.assertEqual([first.ref, third.ref], copies[0].targets)
        self.assertEqual([first.ref, second.ref], source_spell.targets)

    def test_storm_copy_default_keeps_the_original_departed_incarnation(self):
        session = self.session(70710032)
        engine = session.engine
        first = self.add_card(
            engine,
            seat="B",
            name="Generic Copy Target Creature Fixture",
            ref="original-copy-target",
            zone="battlefield",
        )
        second = self.creature_target(engine, seat="C", name="Other Target")
        self.record_prior_spell(engine, "B", 1)
        self.cast_storm(
            engine,
            "Generic Storm Twin Target Fixture",
            ref="incarnation-storm",
            targets=[first.ref, second.ref],
        )
        original = engine.state.stack[0]
        original_snapshot = deepcopy(original.context["target_snapshots"][first.ref])
        engine.move_card(first.object_id, "graveyard", reason="first departure")
        engine.move_card(first.object_id, "battlefield", reason="new incarnation")
        self.assertNotEqual(
            original_snapshot["zone_change_counter"], first.zone_change_counter
        )
        self.begin_top_resolution(engine)
        decision = engine.state.pending_decision
        decision.responses["A"] = {}
        copies = engine._build_storm_copies(engine._storm_completion_context(decision))
        self.assertEqual(1, len(copies))
        self.assertEqual(
            original_snapshot,
            copies[0].context["target_snapshots"][first.ref],
        )
        # Choosing the current public object explicitly is distinct from keeping
        # the departed target, despite the shared physical public reference.
        decision.responses["A"] = {"copy_targets": [[{"ref": first.ref}, {"retain": 1}]]}
        context = engine._storm_completion_context(decision)
        current_copies = engine._build_storm_copies(context)
        self.assertEqual(first.zone_change_counter,
                         current_copies[0].context["target_snapshots"][first.ref]["zone_change_counter"])
        engine.permissions.invalidate_current()
        engine.state.pending_decision = None
        engine._commit_storm_copies(context, current_copies)
        self.resolve_without_choice(engine)
        self.assertTrue(engine.state.cards[first.object_id].tapped)
        self.assertTrue(engine.state.cards[second.object_id].tapped)

    def test_storm_copy_cannot_change_an_original_optional_target_count(self):
        session = self.session(70710033)
        engine = session.engine
        first = self.creature_target(engine, seat="B", name="Original Target")
        second = self.creature_target(engine, seat="C", name="Extra New Target")
        self.record_prior_spell(engine, "B", 1)
        self.cast_storm(
            engine,
            "Generic Storm Optional Twin Target Fixture",
            ref="optional-count-storm",
            targets=[first.ref],
        )
        source_spell = engine.state.stack[0]
        program = engine.semantics.get(source_spell.semantic_key)
        self.assertEqual("trusted", program.trust_level)
        self.assertTrue(program.capability_closure["trusted"])
        self.begin_top_resolution(engine)
        decision = engine.state.pending_decision
        decision.responses["A"] = {"copy_targets": [[first.ref, second.ref]]}
        context = engine._storm_completion_context(decision)
        with self.assertRaisesRegex(GameRuleError, "target.*count|count.*target"):
            engine._build_storm_copies(context)

    def test_storm_partial_retention_actual_commands_from_precast_checkpoint(self):
        session = self.session(70710034)
        engine = session.engine
        names = (
            "Generic Copy Prior Spell Fixture",
            "Generic Storm Twin Target Fixture",
            "Generic Copy Target Return Fixture",
        )
        self.register(engine, *names)
        first = self.add_card(
            engine,
            seat="B",
            name="Generic Copy Target Creature Fixture",
            ref="command-retained-target",
            zone="battlefield",
        )
        second = self.creature_target(engine, seat="C", name="Command Old Target")
        third = self.creature_target(engine, seat="D", name="Command New Target")
        spells = tuple(
            self.add_card(
                engine, seat="A", name=name, ref=f"copy-command-{index}", zone="hand"
            ) for index, name in enumerate(names)
        )
        engine.state.active_player = "A"
        engine.state.phase = "precombat_main"
        engine.state.step = "main"
        engine.state.players["A"].mana_pool.update({"G": 20, "U": 20})
        engine._grant_priority("A")
        engine.pump()
        session.initial_checkpoint = checkpoint_envelope(engine.state)
        session.commands.clear()
        session.decisions.clear()

        def cast(card, targets=()):
            engine.pump()
            projected = StateProjector(self.db, engine.state)._decision("pilot:A")
            offered = projected["ctx"]["legal"]["actions"]
            action_id = "cast:" + card.ref
            self.assertTrue(any(row["id"] == action_id for row in offered))
            result = session.act("pilot:A", {
                "action_id": action_id, "pay": "auto", "targets": list(targets),
            })
            self.assertTrue(result.ok, result.summary)

        def resolve_top():
            count_before = len(engine.state.stack)
            for _ in range(len(engine.active_seats)):
                decision = engine.state.pending_decision
                self.assertEqual("priority", decision.kind)
                result = session.act(f"pilot:{decision.actors[0]}", {"a": "pass"})
                self.assertTrue(result.ok, result.summary)
                if len(engine.state.stack) < count_before or engine.state.pending_decision.kind != "priority":
                    return

        cast(spells[0])
        resolve_top()
        self.assertFalse(engine.state.stack)
        cast(spells[1], (first.ref, second.ref))
        original = engine.state.stack[0]
        self.assertEqual(1, engine.state.stack[-1].context["copy_count"])
        program = engine.semantics.get(original.semantic_key)
        self.assertEqual("trusted", program.trust_level)
        self.assertTrue(program.capability_closure["trusted"])
        cast(spells[2], (first.ref,))
        resolve_top()
        self.assertEqual("hand", first.zone)
        resolve_top()
        self.assertEqual("semantic.storm", engine.state.pending_decision.kind)
        projected = StateProjector(self.db, engine.state)._decision("pilot:A")
        self.assertIsNotNone(projected)
        serialized = json.dumps(projected, sort_keys=True)
        self.assertNotIn("object_id", serialized)
        self.assertNotIn("logical_object_id", serialized)
        for seat in ("B", "C", "D"):
            self.assertIsNone(StateProjector(self.db, engine.state)._decision(f"pilot:{seat}"))
        pending_hash = authoritative_state_hash(engine.state)
        with tempfile.TemporaryDirectory() as temporary:
            pending_dir = Path(temporary) / "pending-copy-choice"
            session.save(pending_dir)
            session = type(session).load(self.db, pending_dir)
        engine = session.engine
        self.assertEqual(pending_hash, authoritative_state_hash(engine.state))
        before = authoritative_state_hash(engine.state)
        for malformed in (
            [[{"retain": True}, {"ref": third.ref}]],
            [[{"retain": 0}, {"ref": "not-a-legal-public-target"}]],
            [[{"retain": 0}]],
        ):
            rejected = session.act("pilot:A", {"action_id": "choose", "copy_targets": malformed})
            self.assertFalse(rejected.ok)
            self.assertEqual(before, authoritative_state_hash(engine.state))
        unauthorized = session.act("pilot:B", {"action_id": "choose", "copy_targets": [[first.ref, third.ref]]})
        self.assertFalse(unauthorized.ok)
        self.assertEqual(before, authoritative_state_hash(engine.state))
        result = session.act("pilot:A", {
            "action_id": "choose", "copy_targets": [[{"retain": 0}, {"ref": third.ref}]],
        })
        self.assertTrue(result.ok, result.summary)
        copies = [item for item in engine.state.stack if item.kind == "spell_copy"]
        self.assertEqual(1, len(copies))
        self.assertEqual([first.ref, third.ref], copies[0].targets)
        resolve_top()
        self.assertFalse(engine.state.cards[first.object_id].tapped)
        self.assertFalse(engine.state.cards[second.object_id].tapped)
        self.assertTrue(engine.state.cards[third.object_id].tapped)
        resolve_top()
        self.assertTrue(engine.state.cards[second.object_id].tapped)
        with tempfile.TemporaryDirectory() as temporary:
            record_dir = Path(temporary) / "copy-command-record"
            session.save(record_dir)
            replay = replay_record(record_dir, self.db, verify=True)
        self.assertTrue(replay["ok"], replay)
        self.assertEqual(authoritative_state_hash(engine.state), replay["final_state_hash"])

    def test_generic_copy_owner_uses_the_same_pinned_target_assignment(self):
        """Owner/command witness; the generic copier is not a trusted card claim."""
        session = self.session(70710035)
        engine = session.engine
        first = self.add_card(engine, seat="B", name="Generic Copy Target Creature Fixture",
                              ref="generic-copy-original", zone="battlefield")
        second = self.creature_target(engine, seat="C", name="Generic Copy Other")
        third = self.creature_target(engine, seat="D", name="Generic Copy New")
        self.cast_storm(engine, "Generic Storm Twin Target Fixture", ref="generic-copy-spell",
                        targets=[first.ref, second.ref])
        self.resolve_without_choice(engine)  # Zero prior casts produce no Storm copies.
        original = engine.state.stack[-1]
        snapshot = deepcopy(original.context["target_snapshots"][first.ref])
        engine.move_card(first.object_id, "hand", reason="generic copy departure")
        effect = {"op": "copy_stack_item", "stack": original.ref}
        program = SemanticProgram(key="fixture:generic-copy-choice", label="Generic copy owner fixture",
            ability_id="fixture:generic-copy-choice", oracle_id=None,
            trust_level="provisional", requires_arbiter=True, effects=[effect])
        engine.semantics.put(program)
        ref = engine._next_ref("S")
        source = StackItem(stack_id=engine._stable_runtime_id("stack", ref), ref=ref,
            kind="triggered_ability", controller="A", label=program.label,
            semantic_key=program.key, visibility=list(engine.seats))
        engine.state.stack.append(source)
        engine.permissions.invalidate_current()
        engine.state.pending_decision = None
        engine._begin_registered_semantic_choice(item=source, effect=effect, remaining=[],
            destination=None, note="generic owner diagnostic", instruction_pointer=0)
        self.assertEqual("semantic.choice", engine.state.pending_decision.kind)
        before = authoritative_state_hash(engine.state)
        invalid = session.act("pilot:A", {"action_id": "choose", "targets": [
            {"retain": 0}, {"ref": "not-a-public-target"},
        ]})
        self.assertFalse(invalid.ok)
        self.assertEqual(before, authoritative_state_hash(engine.state))
        accepted = session.act("pilot:A", {"action_id": "choose", "targets": [
            {"retain": 0}, {"ref": third.ref},
        ]})
        self.assertTrue(accepted.ok, accepted.summary)
        copied = next(item for item in engine.state.stack if item.kind == "spell_copy")
        self.assertEqual([first.ref, third.ref], copied.targets)
        self.assertEqual(snapshot, copied.context["target_snapshots"][first.ref])
        self.resolve_without_choice(engine)
        self.assertTrue(engine.state.cards[third.object_id].tapped, repr({
            "copy_targets": copied.targets,
            "copy_context_keys": sorted(copied.context),
            "stack": [(item.ref, item.kind, item.semantic_key) for item in engine.state.stack],
            "second_tapped": engine.state.cards[second.object_id].tapped,
            "decision_kind": engine.state.pending_decision.kind if engine.state.pending_decision else None,
        }))
        self.assertFalse(engine.state.cards[second.object_id].tapped)

    def test_storm_and_prowess_share_one_trigger_order_batch(self):
        session = self.session(7024005)
        engine = session.engine
        self.register(engine, "Monastery Swiftspear", "Weather the Storm")
        prowess = self.add_card(
            engine,
            seat="A",
            name="Monastery Swiftspear",
            ref="storm-prowess-source",
            zone="battlefield",
        )
        self.cast_storm(
            engine,
            "Weather the Storm",
            ref="storm-prowess-spell",
        )

        self.assertEqual("trigger.order", engine.state.pending_decision.kind)
        batch = engine.state.pending_trigger_batches[0]
        self.assertEqual(2, len(batch.items))
        self.assertEqual(
            1,
            sum(item.source_ability_id == STORM_SEMANTIC_KEY for item in batch.items),
        )
        self.assertTrue(
            any(item.source_object_id == prowess.object_id for item in batch.items)
        )
        self.assertFalse(
            any(item.semantic_key == STORM_SEMANTIC_KEY for item in engine.state.stack)
        )

    def test_spell_copies_do_not_increase_the_next_storm_count(self):
        session = self.session(7024006)
        engine = session.engine
        self.record_prior_spell(engine, "B", 1)
        self.cast_storm(
            engine,
            "Weather the Storm",
            ref="first-counted-storm",
        )
        self.resolve_without_choice(engine)
        self.assertEqual(1, sum(item.kind == "spell_copy" for item in engine.state.stack))
        self.cast_storm(
            engine,
            "Weather the Storm",
            ref="second-counted-storm",
        )
        trigger = engine.state.stack[-1]

        self.assertEqual(STORM_SEMANTIC_KEY, trigger.semantic_key)
        self.assertEqual(2, trigger.context["copy_count"])
        self.assertEqual(3, len(engine._current_turn_history("spell_cast")))

    def test_runtime_requires_typed_storm_descriptor(self):
        session = self.session(7024007)
        engine = session.engine
        self.record_prior_spell(engine, "B", 1)
        with patch("quorune.storm.compiled_storm_specs", return_value=()):
            source = self.cast_storm(
                engine,
                "Weather the Storm",
                ref="descriptor-required-storm",
            )

        self.assertFalse(
            any(item.semantic_key == STORM_SEMANTIC_KEY for item in engine.state.stack)
        )
        self.assertTrue(
            any(item.card_object_id == source.object_id for item in engine.state.stack)
        )

    def test_stale_or_malformed_storm_choice_rolls_back(self):
        session = self.session(7024008)
        engine = session.engine
        _source, _trigger, first, second = self.targeted_storm_choice(session)
        engine.move_card(
            second.object_id,
            "graveyard",
            reason="focused stale Storm submission",
        )
        before = authoritative_state_hash(engine.state)
        result = session.act(
            "pilot:A",
            {
                "action_id": "choose",
                "copy_targets": [[first.ref], [second.ref]],
            },
        )
        self.assertFalse(result.ok)
        self.assertEqual(before, authoritative_state_hash(engine.state))

        session = self.session(7024009)
        engine = session.engine
        self.targeted_storm_choice(session)
        malformed = deepcopy(engine.state.pending_decision.continuation)
        malformed["selection"]["payload"]["copy_count"] = 99
        engine.state.pending_decision.continuation = malformed
        before = authoritative_state_hash(engine.state)
        result = session.act(
            "pilot:A",
            {"action_id": "choose", "copy_targets": [[], []]},
        )
        self.assertFalse(result.ok)
        self.assertEqual(before, authoritative_state_hash(engine.state))

    def test_four_player_storm_choice_is_public_and_replays_exactly(self):
        session = self.session(7024010, players=4)
        engine = session.engine
        _source, _trigger, first, second = self.targeted_storm_choice(
            session,
            prior_spells=1,
        )
        projected = StateProjector(self.db, engine.state)._decision("pilot:A")
        self.assertIsNotNone(projected)
        serialized = json.dumps(projected, sort_keys=True)
        self.assertNotIn("object_id", serialized)
        self.assertNotIn("logical_object_id", serialized)
        self.assertIn(first.ref, serialized)
        self.assertIn(second.ref, serialized)
        for seat in ("B", "C", "D"):
            self.assertIsNone(
                StateProjector(self.db, engine.state)._decision(f"pilot:{seat}")
            )
        session.initial_checkpoint = checkpoint_envelope(engine.state)
        session.commands.clear()
        session.decisions.clear()

        result = session.act(
            "pilot:A",
            {"action_id": "choose", "copy_targets": [[second.ref]]},
        )

        self.assertTrue(result.ok, result.summary)
        expected_hash = authoritative_state_hash(engine.state)
        with tempfile.TemporaryDirectory() as temporary:
            record_dir = Path(temporary) / "storm-record"
            session.save(record_dir)
            replay = replay_record(record_dir, self.db, verify=True)
        self.assertTrue(replay["ok"], replay)
        self.assertEqual(expected_hash, replay["final_state_hash"])


if __name__ == "__main__":
    unittest.main()
