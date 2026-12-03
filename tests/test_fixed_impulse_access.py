from __future__ import annotations

from dataclasses import replace
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from common import ROOT, keep_all, make_session, pass_current, load_fixture_decks
from inherited_composition_fixture import InheritedNativeFixture
from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.deck import DeckDefinition, DeckEntry
from quorune.rules.impulse_spawn_settlement import UPKEEP_EXILE_TYPE_TOKENS_CAPABILITY
from test_controller_creature_keyword_absence import register_card
import test_greatest_artifact_upkeep as native_upkeep
from quorune.carddb import CardDatabase
from quorune.compiler.program_generation import register_generated_programs
from quorune.errors import GameRuleError
from quorune.impulse_access import (
    ImpulseAccessRequest,
    commit_fixed_impulse_access,
    prepare_fixed_impulse_access,
    resolve_fixed_impulse_access,
    temporary_play_permission_is_current,
)
from quorune.impulse_access_model import ImpulseAccessDuration
from quorune.model import CardInstance
from quorune.oracle_ir import compile_oracle_card, generated_programs
from quorune.projection import ProjectionCursor, StateProjector
from quorune.record import (
    authoritative_state_hash,
    checkpoint_envelope,
    replay_record,
)
from quorune.rules.capabilities import (
    CapabilityRegistry,
    load_default_capability_registry,
)
from quorune.semantic_runtime import ImpulseAccessIntent
from quorune.session import CommanderSession
from quorune.zone_transitions import ZoneTransitionOwner
from scripts.build_test_database import build_fixture_database


REGISTRY_PATH = ROOT / "quorune" / "rules" / "capability-registry.json"


def focused_card_database(directory: str) -> CardDatabase:
    database = Path(directory) / "fixed-impulse-access.sqlite3"
    build_fixture_database(
        [
            ROOT / "tests" / "fixtures" / "scryfall-exact-lists.json",
            ROOT / "tests" / "fixtures" / "fixed-impulse-access.json",
        ],
        database,
    )
    return CardDatabase(database)


class FixedImpulseAccessCompilerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.temporary = tempfile.TemporaryDirectory()
        cls.db = focused_card_database(cls.temporary.name)
        cls.capabilities = load_default_capability_registry()

    @classmethod
    def tearDownClass(cls) -> None:
        cls.db.close()
        cls.temporary.cleanup()

    def test_fixed_impulse_access_compiles_across_spell_trigger_and_activation(
        self,
    ) -> None:
        expected = {
            "Fixed Impulse Spark": "fixed-impulse-access-turn-v1",
            "Fixed Impulse Wave": "fixed-impulse-access-next-turn-v1",
            "Fixed Impulse Adept": "fixed-impulse-access-turn-v1",
            "Fixed Impulse Engine": "fixed-impulse-access-next-turn-v1",
        }
        for name, template_id in expected.items():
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
                    if node.template_id == template_id
                ]
                self.assertEqual("exact", ir.status)
                self.assertEqual(1, len(nodes))
                node = nodes[0]
                self.assertTrue(node.exact)
                self.assertIn(
                    "zone.impulse_access.fixed",
                    node.capability_dependencies,
                )
                self.assertEqual("fixed_impulse_access", node.effects[0]["op"])
                self.assertGreater(node.effects[0]["count"], 0)
                span = record.oracle_text[node.span.start : node.span.end]
                self.assertIn("exile the top", span.casefold())
                programs = [
                    program
                    for program in generated_programs(
                        self.db,
                        record,
                        trust_level="trusted",
                        capability_registry=self.capabilities,
                        capability_profile="commander_review",
                    )
                    if program.provenance.get("template_id") == template_id
                ]
                self.assertEqual(1, len(programs))
                self.assertTrue(programs[0].capability_closure["trusted"])

    def test_open_and_restricted_impulse_access_remain_residual(self) -> None:
        base = self.db.lookup("Fixed Impulse Spark")
        from test_public_query_effect_amounts import query_amount_record
        promoted = compile_oracle_card(query_amount_record(
            'Exile the top two cards of your library. You may play them this turn. Draw a card.',
            suffix=365211003), capability_registry=self.capabilities, capability_profile='commander_review')
        self.assertEqual('exact', promoted.status, promoted.material_residuals)
        node = promoted.faces[0].nodes[0]
        self.assertEqual(['fixed_impulse_access', 'draw'], [effect['op'] for effect in node.effects])
        self.assertEqual(2, node.effects[0]['count'])
        self.assertEqual('until_end_of_turn', node.effects[0]['duration'])
        self.assertEqual(1, node.effects[1]['count'])
        self.assertTrue(node.effects[1]['private'])
        self.assertIn('resolution.effect_program.closed_components', node.capability_dependencies)
        variants = (
            "Exile the top X cards of your library. You may play them this turn.",
            "Exile the top two cards of target player's library. You may play them this turn.",
            "Exile the top two cards of your library. You may cast them this turn.",
            "Exile the top two cards of your library. You may play them without paying their mana costs.",
            "Exile the top two cards of your library. You may play one of them this turn.",
            "Exile the top two cards of your library. You may play them this turn. Draw cards equal to the number played this way.",
            "During your turn, exile the top two cards of your library. You may play them this turn.",
            "Exile the top card of your library. You may play them this turn.",
        )
        for index, text in enumerate(variants, start=1):
            with self.subTest(text=text):
                ir = compile_oracle_card(
                    replace(
                        base,
                        oracle_id=(
                            f"51000000-0000-4000-8000-{100 + index:012d}"
                        ),
                        oracle_text=text,
                    ),
                    capability_registry=self.capabilities,
                    capability_profile="commander_review",
                )
                self.assertNotEqual("exact", ir.status)
                self.assertTrue(ir.material_residuals)

    def test_impulse_access_dependency_and_compiler_mutations_fail_closed(
        self,
    ) -> None:
        record = self.db.lookup("Fixed Impulse Spark")
        for dependency_id in (
            "trigger.event.normalized_zone_change",
            "trigger.placement.apnap",
            "zone.change.destination_replacement",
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
                    record,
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
            "quorune.oracle_ir.fixed_impulse_access_effect_template",
            return_value=None,
        ):
            ir = compile_oracle_card(
                record,
                capability_registry=self.capabilities,
                capability_profile="commander_review",
            )
        self.assertNotEqual("exact", ir.status)
        self.assertFalse(
            any(
                node.template_id
                and node.template_id.startswith("fixed-impulse-access-")
                for face in ir.faces
                for node in face.nodes
            )
        )


class FixedImpulseAccessRuntimeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.temporary = tempfile.TemporaryDirectory()
        cls.db = focused_card_database(cls.temporary.name)
        from quorune.deck import DeckLoader

        cls.mishra, cls.zimone = load_fixture_decks(cls.db)
        cls.capabilities = load_default_capability_registry()

    @classmethod
    def tearDownClass(cls) -> None:
        cls.db.close()
        cls.temporary.cleanup()

    def session(self, seed: int, *, players: int = 4):
        session = make_session(
            self.db,
            self.mishra,
            self.zimone,
            players=players,
            seed=seed,
            auto_pass_empty=False,
        )
        keep_all(session)
        engine = session.engine
        engine.permissions.invalidate_current()
        engine.state.pending_decision = None
        engine.state.pending_trigger_batches.clear()
        engine.state.stack.clear()
        engine.state.priority_player = None
        engine.state.priority_passes = []
        session.commands.clear()
        session.decisions.clear()
        return session

    def register(self, engine, *names: str) -> None:
        register_generated_programs(
            self.db,
            engine.semantics,
            tuple(self.db.lookup(name) for name in names),
            trust_level="provisional",
            capability_registry=self.capabilities,
            capability_profile=engine.state.config.review_profile,
            promote_exact_runtime_handlers=True,
            promote_exact_trigger_programs=True,
            promote_exact_effect_programs=True,
            promote_exact_capability_declarations=True,
        )

    def add_card(
        self,
        engine,
        *,
        seat: str,
        name: str,
        ref: str,
        zone: str,
    ) -> CardInstance:
        record = self.db.lookup(name)
        card = CardInstance(
            object_id=f"fixed-impulse:{ref}",
            ref=ref,
            oracle_id=record.oracle_id,
            printed_name=record.name,
            owner=seat,
            controller=seat,
            zone=zone,
            zone_timestamp=engine.state.timestamp_sequence + 1,
            known_to=[seat],
        )
        engine.state.cards[card.object_id] = card
        engine.state.players[seat].zones[zone].append(card.object_id)
        return card

    @staticmethod
    def clear_library(engine, seat: str) -> None:
        for object_id in list(engine.state.players[seat].zones["library"]):
            engine.move_card(object_id, "outside", log=False)

    @staticmethod
    def issue_main_priority(engine, seat: str = "A") -> None:
        engine.state.active_player = seat
        engine.state.phase = "precombat_main"
        engine.state.step = "main"
        engine.state.priority_passes = []
        engine.state.players[seat].land_plays_remaining = 1
        engine.permissions.invalidate_current()
        engine.state.pending_decision = None
        engine._grant_priority(seat)
        engine._issue_priority(seat)

    @staticmethod
    def legal_actions(session, seat: str = "A") -> list[dict]:
        decision = session.packet(f"pilot:{seat}", full=True)["decision"]
        return list(decision["legal_actions"])

    @staticmethod
    def resolve_top(engine) -> None:
        engine.permissions.invalidate_current()
        engine.state.pending_decision = None
        engine.state.priority_player = None
        engine._prepare_stack_resolution()

    def cast_fixed_impulse_spark(self, engine, *, ref: str) -> CardInstance:
        self.register(engine, "Fixed Impulse Spark")
        source = self.add_card(
            engine,
            seat="A",
            name="Fixed Impulse Spark",
            ref=ref,
            zone="hand",
        )
        engine.state.active_player = "A"
        engine.state.phase = "precombat_main"
        engine.state.step = "main"
        engine.state.pending_decision = None
        engine.state.priority_player = "A"
        engine.state.priority_passes = []
        engine.state.players["A"].mana_pool.update({"C": 8, "R": 2})
        engine._cast("A", {"card": source.ref})
        return source

    def test_owner_commits_top_first_and_as_many_as_possible(self) -> None:
        session = self.session(7202501)
        engine = session.engine
        self.clear_library(engine, "A")
        bottom = self.add_card(
            engine,
            seat="A",
            name="Panharmonicon",
            ref="impulse-bottom",
            zone="library",
        )
        middle = self.add_card(
            engine,
            seat="A",
            name="Island",
            ref="impulse-middle",
            zone="library",
        )
        top = self.add_card(
            engine,
            seat="A",
            name="Sol Ring",
            ref="impulse-top",
            zone="library",
        )

        result = resolve_fixed_impulse_access(
            engine,
            ImpulseAccessRequest(
                actor="A",
                player="A",
                count=5,
                duration=ImpulseAccessDuration.END_OF_TURN,
                reason="fixed impulse-access owner test",
            ),
        )

        self.assertEqual((top.ref, middle.ref, bottom.ref), result.exiled_refs)
        self.assertEqual(result.exiled_refs, result.moved_refs)
        self.assertFalse(engine.state.players["A"].zones["library"])
        self.assertEqual(["exile", "exile", "exile"], [
            top.zone,
            middle.zone,
            bottom.zone,
        ])
        self.assertTrue(
            all(
                card.annotations["temporary_play_permission"]["player"] == "A"
                for card in (top, middle, bottom)
            )
        )

    def test_impulse_stale_plan_and_malformed_intent_fail_before_mutation(
        self,
    ) -> None:
        session = self.session(7202502)
        engine = session.engine
        self.clear_library(engine, "A")
        for index, name in enumerate(("Island", "Sol Ring", "Panharmonicon")):
            self.add_card(
                engine,
                seat="A",
                name=name,
                ref=f"stale-{index}",
                zone="library",
            )
        plan = prepare_fixed_impulse_access(
            engine,
            ImpulseAccessRequest(
                "A",
                "A",
                2,
                ImpulseAccessDuration.END_OF_TURN,
                "stale fixed impulse-access plan",
            ),
        )
        library = engine.state.players["A"].zones["library"]
        library.insert(0, library.pop())
        before = authoritative_state_hash(engine.state)

        with self.assertRaisesRegex(GameRuleError, "library top changed"):
            commit_fixed_impulse_access(engine, plan)
        self.assertEqual(before, authoritative_state_hash(engine.state))
        with self.assertRaises(ValueError):
            ImpulseAccessIntent(
                "A",
                "A",
                0,
                ImpulseAccessDuration.END_OF_TURN,
                "malformed fixed impulse access",
            )
        self.assertEqual(before, authoritative_state_hash(engine.state))

    def test_compiled_impulse_access_uses_ordinary_land_and_cast_owners(
        self,
    ) -> None:
        session = self.session(7202503)
        engine = session.engine
        self.clear_library(engine, "A")
        land = self.add_card(
            engine,
            seat="A",
            name="Island",
            ref="play-exiled-land",
            zone="library",
        )
        spell = self.add_card(
            engine,
            seat="A",
            name="Panharmonicon",
            ref="cast-exiled-spell",
            zone="library",
        )
        self.cast_fixed_impulse_spark(engine, ref="compiled-impulse")
        self.resolve_top(engine)

        self.assertEqual("exile", land.zone)
        self.assertEqual("exile", spell.zone)
        self.issue_main_priority(engine)
        actions = self.legal_actions(session)
        self.assertIn(f"play-land:{land.ref}", {row["id"] for row in actions})
        self.assertIn(f"cast:{spell.ref}", {row["id"] for row in actions})

        played = session.act(
            "pilot:A",
            {"action_id": f"play-land:{land.ref}"},
        )
        self.assertTrue(played.ok, played.summary)
        self.assertEqual("battlefield", land.zone)
        self.assertEqual(0, engine.state.players["A"].land_plays_remaining)
        self.assertNotIn("temporary_play_permission", land.annotations)

        self.issue_main_priority(engine)
        cast = session.act(
            "pilot:A",
            {
                "action_id": f"cast:{spell.ref}",
                "pay": "manual",
                "payment": {"C": 4},
            },
        )
        self.assertTrue(cast.ok, cast.summary)
        self.assertEqual("stack", spell.zone)
        self.assertNotIn("temporary_play_permission", spell.annotations)

    def test_only_actual_exile_arrivals_receive_permission_and_incarnation_resets(
        self,
    ) -> None:
        session = self.session(7202507)
        engine = session.engine
        self.clear_library(engine, "A")
        reaches_exile = self.add_card(
            engine,
            seat="A",
            name="Island",
            ref="actual-exile-arrival",
            zone="library",
        )
        redirected = self.add_card(
            engine,
            seat="A",
            name="Panharmonicon",
            ref="redirected-exile-arrival",
            zone="library",
        )
        original_move = ZoneTransitionOwner.move_cards_simultaneously

        def redirect_first(owner, moves, **kwargs):
            requested = list(moves)
            return original_move(
                owner,
                [
                    (requested[0][0], "hand"),
                    (requested[1][0], requested[1][1]),
                ],
                **kwargs,
            )

        with patch.object(
            ZoneTransitionOwner,
            "move_cards_simultaneously",
            autospec=True,
            side_effect=redirect_first,
        ):
            result = resolve_fixed_impulse_access(
                engine,
                ImpulseAccessRequest(
                    "A",
                    "A",
                    2,
                    ImpulseAccessDuration.END_OF_TURN,
                    "actual exile arrival test",
                ),
            )

        self.assertEqual("hand", redirected.zone)
        self.assertNotIn("temporary_play_permission", redirected.annotations)
        self.assertEqual((reaches_exile.ref,), result.exiled_refs)
        self.assertIn("temporary_play_permission", reaches_exile.annotations)

        granted_incarnation = reaches_exile.logical_object_id
        physical_id = reaches_exile.object_id
        engine.move_card(reaches_exile.object_id, "hand", log=False)
        self.assertNotEqual(granted_incarnation, reaches_exile.logical_object_id)
        self.assertNotIn("temporary_play_permission", reaches_exile.annotations)
        engine.move_card(reaches_exile.object_id, "exile", log=False)
        self.assertEqual(physical_id, reaches_exile.object_id)
        self.assertNotEqual(granted_incarnation, reaches_exile.logical_object_id)
        self.assertNotIn("temporary_play_permission", reaches_exile.annotations)

    def test_permissions_expire_at_current_or_next_extra_turn_cleanup(
        self,
    ) -> None:
        session = self.session(7202504)
        engine = session.engine
        engine.state.active_player = "A"
        self.clear_library(engine, "A")
        current = self.add_card(
            engine,
            seat="A",
            name="Island",
            ref="expires-current",
            zone="library",
        )
        resolve_fixed_impulse_access(
            engine,
            ImpulseAccessRequest(
                "A",
                "A",
                1,
                ImpulseAccessDuration.END_OF_TURN,
                "current-turn duration test",
            ),
        )
        current_permission = current.annotations["temporary_play_permission"]
        self.assertTrue(
            temporary_play_permission_is_current(
                engine.state,
                "A",
                current,
                current_permission,
            )
        )
        engine.state.phase = "ending"
        engine.state.step = "cleanup"
        engine._finish_cleanup()
        self.assertNotIn("temporary_play_permission", current.annotations)

        session = self.session(7202508)
        engine = session.engine
        self.clear_library(engine, "A")
        next_turn = self.add_card(
            engine,
            seat="A",
            name="Panharmonicon",
            ref="expires-next-extra",
            zone="library",
        )
        resolve_fixed_impulse_access(
            engine,
            ImpulseAccessRequest(
                "A",
                "A",
                1,
                ImpulseAccessDuration.END_OF_NEXT_TURN,
                "next-turn duration test",
            ),
        )
        for expected in "BCD":
            engine.permissions.invalidate_current()
            engine.state.pending_decision = None
            engine.state.phase = "ending"
            engine.state.step = "cleanup"
            engine._finish_cleanup()
            self.assertEqual(expected, engine.state.active_player)
            self.assertIn("temporary_play_permission", next_turn.annotations)
        engine.schedule_extra_turn("A", source="impulse duration test")
        engine.permissions.invalidate_current()
        engine.state.pending_decision = None
        engine.state.phase = "ending"
        engine.state.step = "cleanup"
        engine._finish_cleanup()
        self.assertEqual("A", engine.state.active_player)
        self.assertTrue(engine.state.current_turn.extra)
        permission = next_turn.annotations["temporary_play_permission"]
        self.assertTrue(
            temporary_play_permission_is_current(
                engine.state,
                "A",
                next_turn,
                permission,
            )
        )
        engine.permissions.invalidate_current()
        engine.state.pending_decision = None
        engine.state.phase = "ending"
        engine.state.step = "cleanup"
        engine._finish_cleanup()
        self.assertNotIn("temporary_play_permission", next_turn.annotations)

    def test_public_exile_projection_is_stable_across_hidden_top_orders(self) -> None:
        sessions = [self.session(7202509), self.session(7202509)]
        top_orders = [
            ("projection-a", "projection-b", "projection-c"),
            ("projection-c", "projection-b", "projection-a"),
        ]
        cursors: list[dict[str, ProjectionCursor]] = []
        physical_ids: set[str] = set()
        for session, top_order in zip(sessions, top_orders, strict=True):
            engine = session.engine
            self.clear_library(engine, "A")
            cards = {
                "projection-a": "Island",
                "projection-b": "Sol Ring",
                "projection-c": "Panharmonicon",
            }
            for ref in reversed(top_order):
                card = self.add_card(
                    engine,
                    seat="A",
                    name=cards[ref],
                    ref=ref,
                    zone="library",
                )
                physical_ids.add(card.object_id)
            seat_cursors: dict[str, ProjectionCursor] = {}
            for seat in "BCD":
                cursor = ProjectionCursor()
                StateProjector(self.db, engine.state).packet(
                    f"pilot:{seat}",
                    cursor,
                    force_full=True,
                )
                seat_cursors[seat] = cursor
            cursors.append(seat_cursors)
            result = resolve_fixed_impulse_access(
                engine,
                ImpulseAccessRequest(
                    "A",
                    "A",
                    3,
                    ImpulseAccessDuration.END_OF_TURN,
                    "projection order privacy test",
                ),
            )
            self.assertEqual(top_order, result.exiled_refs)

        for seat in "BCD":
            projectors = [
                StateProjector(self.db, session.engine.state)
                for session in sessions
            ]
            full = [
                projector.packet(
                    f"pilot:{seat}",
                    ProjectionCursor(),
                    force_full=True,
                )
                for projector in projectors
            ]
            delta = [
                projector.packet(f"pilot:{seat}", cursors[index][seat])
                for index, projector in enumerate(projectors)
            ]
            comparable_states = []
            for packet in full:
                state = dict(packet["state"])
                state.pop("game", None)
                comparable_states.append(state)
            self.assertEqual(comparable_states[0], comparable_states[1])
            self.assertEqual(full[0].get("events"), full[1].get("events"))
            self.assertEqual(delta[0]["patch"], delta[1]["patch"])
            self.assertEqual(delta[0].get("events"), delta[1].get("events"))
            exile = full[0]["state"]["players"]["A"]["ex"]
            self.assertEqual(
                {"projection-a", "projection-b", "projection-c"},
                {card["id"] for card in exile},
            )
            serialized = json.dumps({"full": full[0], "delta": delta[0]})
            self.assertTrue(
                all(
                    "library" not in player
                    for player in full[0]["state"]["players"].values()
                )
            )
            for object_id in physical_ids:
                self.assertNotIn(object_id, serialized)
            impulse_events = [
                event
                for event in full[0].get("events", [])
                if event["c"] == "library.impulse_access"
            ]
            self.assertEqual(1, len(impulse_events))
            self.assertNotIn("d", impulse_events[0])

        analyst_exile = StateProjector(
            self.db,
            sessions[0].engine.state,
        )._snapshot("analyst")["players"]["A"]["ex"]
        self.assertEqual(top_orders[0], tuple(card["id"] for card in analyst_exile))
        public_history = StateProjector(
            self.db,
            sessions[0].engine.state,
        ).event_page("pilot:B")
        impulse_history = next(
            event
            for event in public_history["events"]
            if event["code"] == "library.impulse_access"
        )
        self.assertEqual(
            {"id", "code", "actor", "summary", "importance"},
            set(impulse_history),
        )

        graveyard_first = self.add_card(
            sessions[0].engine,
            seat="A",
            name="Island",
            ref="graveyard-z",
            zone="graveyard",
        )
        graveyard_second = self.add_card(
            sessions[0].engine,
            seat="A",
            name="Sol Ring",
            ref="graveyard-a",
            zone="graveyard",
        )
        projected_graveyard = StateProjector(
            self.db,
            sessions[0].engine.state,
        )._snapshot("pilot:B")["players"]["A"]["gy"]
        self.assertEqual(
            [graveyard_first.ref, graveyard_second.ref],
            [card["id"] for card in projected_graveyard[-2:]],
        )

    def test_all_illegal_target_prevents_impulse_access(self) -> None:
        session = self.session(7202506)
        engine = session.engine
        self.clear_library(engine, "A")
        top = self.add_card(
            engine,
            seat="A",
            name="Island",
            ref="target-gated-impulse-top",
            zone="library",
        )
        spell = self.add_card(
            engine,
            seat="A",
            name="Blazing Crescendo",
            ref="target-gated-impulse",
            zone="hand",
        )
        target = self.add_card(
            engine,
            seat="B",
            name="Bloom Tender",
            ref="departing-impulse-target",
            zone="battlefield",
        )
        self.register(engine, "Blazing Crescendo")
        engine.state.players["A"].mana_pool.update({"C": 1, "R": 1})
        self.issue_main_priority(engine)
        action = next(
            row
            for row in self.legal_actions(session)
            if row["id"] == f"cast:{spell.ref}"
        )
        self.assertIn(target.ref, action["target_schema"]["legal_refs"])
        cast = session.act(
            "pilot:A",
            {
                "action_id": action["id"],
                "targets": [target.ref],
                "pay": "manual",
                "payment": {"C": 1, "R": 1},
            },
        )
        self.assertTrue(cast.ok, cast.summary)
        self.assertEqual("stack", spell.zone)

        engine.move_card(
            target.object_id,
            "graveyard",
            reason="response",
            log=False,
        )
        self.resolve_top(engine)

        self.assertFalse(engine.state.stack)
        self.assertEqual("graveyard", spell.zone)
        self.assertEqual("library", top.zone)
        self.assertNotIn("temporary_play_permission", top.annotations)

    def test_four_player_impulse_access_is_public_privacy_safe_and_replays(
        self,
    ) -> None:
        session = self.session(7202505)
        engine = session.engine
        self.clear_library(engine, "A")
        first = self.add_card(
            engine,
            seat="A",
            name="Island",
            ref="public-impulse-land",
            zone="library",
        )
        second = self.add_card(
            engine,
            seat="A",
            name="Panharmonicon",
            ref="public-impulse-spell",
            zone="library",
        )
        self.cast_fixed_impulse_spark(engine, ref="replay-impulse")
        engine._issue_priority("A")
        session.initial_checkpoint = checkpoint_envelope(engine.state)
        session.commands.clear()
        session.decisions.clear()

        while any(item.kind == "spell" for item in engine.state.stack):
            pass_current(session)

        self.assertEqual(["exile", "exile"], [first.zone, second.zone])
        for seat in engine.seats:
            snapshot = StateProjector(self.db, engine.state)._snapshot(
                f"pilot:{seat}"
            )
            serialized = json.dumps(snapshot, sort_keys=True)
            self.assertNotIn(first.object_id, serialized)
            self.assertNotIn(second.object_id, serialized)
            self.assertIn(first.ref, serialized)
            self.assertIn(second.ref, serialized)
        expected_hash = authoritative_state_hash(engine.state)
        with tempfile.TemporaryDirectory() as temporary:
            record_dir = Path(temporary) / "fixed-impulse-record"
            session.save(record_dir)
            loaded = CommanderSession.load(self.db, record_dir)
            original_packet = session.packet(
                "pilot:B",
                full=True,
                cursor_key="impulse-reconnect-original",
            )
            loaded_packet = loaded.packet(
                "pilot:B",
                full=True,
                cursor_key="impulse-reconnect-loaded",
            )
            self.assertEqual(original_packet["state"], loaded_packet["state"])
            loaded_permissions = {
                card.ref: card.annotations.get("temporary_play_permission")
                for card in loaded.state.cards.values()
                if card.ref in {first.ref, second.ref}
            }
            self.assertEqual(
                {
                    first.ref: first.annotations["temporary_play_permission"],
                    second.ref: second.annotations["temporary_play_permission"],
                },
                loaded_permissions,
            )
            replay = replay_record(record_dir, self.db, verify=True)
        self.assertTrue(replay["ok"], replay)
        self.assertEqual(expected_hash, replay["final_state_hash"])


DRACOSAUR = "Bonehoard Dracosaur"
PROFILE = "commander_review"


class UpkeepExileTypeTokensTests(InheritedNativeFixture, unittest.TestCase):
    start_upkeep = native_upkeep.GreatestArtifactUpkeepTests.start_upkeep

    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        path = Path(cls.temporary.name) / "upkeep-exile-types.sqlite3"
        fixtures = ROOT / "tests/fixtures"
        build_fixture_database([
            fixtures / "bound-effect-program-cards.json",
            fixtures / "event-damage-source-cards.json",
            fixtures / "upkeep-exile-type-tokens-cards.json",
        ], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Upkeep exile types", [
            DeckEntry("Generic Bound Commander", 1, "commander"),
            DeckEntry("Generic Bound Plains", 30),
        ], ["Generic Bound Commander"])

    def scene(self, seed, first, second):
        game = self.session(seed)
        source = self.add(game.engine, DRACOSAUR)
        second = self.add(game.engine, second, zone="library", ref="upkeep-exile-second")
        first = self.add(game.engine, first, zone="library", ref="upkeep-exile-first")
        self.assert_closed(game, source)
        return game, source, first, second

    def until(self, game, predicate):
        for _ in range(4):
            super().until(game, lambda current: predicate(current)
                          or current.state.pending_decision.kind == "cleanup.discard")
            if predicate(game):
                return
            principal, = game.pending_principals()
            actor = principal.removeprefix("pilot:")
            decision = game.state.pending_decision.payload_by_actor[actor]
            cards = [row["id"] for row in decision["hand"][:decision["count"]]]
            action = game.act(principal, {"action_id": "discard", "cards": cards})
            self.assertTrue(action.ok, action.summary)
        self.fail("Unable to finish ordinary cleanup discards")

    def actions_for_a(self, game):
        self.priority(game, "A")
        return {row["id"] for row in game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]}

    def tokens(self, game):
        rows = [card for card in game.state.cards.values()
                if card.zone == "battlefield" and card.controller == "A" and card.is_token]
        ordered = sorted(rows, key=lambda card: card.zone_timestamp)
        return [(game.engine._type_parts(game.engine._effective_card_data(card)["type_line"])[1], card)
                for card in ordered]

    def test_upkeep_token_ability_requires_exact_scope_result_and_play_duration(self):
        record = self.db.lookup(DRACOSAUR)
        ir = compile_oracle_card(record, capability_registry=self.registry, capability_profile=PROFILE)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        face, = ir.faces
        trigger, = (node for node in face.nodes if node.event == "step.begin")
        self.assertIn(UPKEEP_EXILE_TYPE_TOKENS_CAPABILITY, trigger.capability_dependencies)
        bound, runtime_registry = register_card(self.db, self.registry, DRACOSAUR)
        self.assertTrue(bound["strict_capability_ready"], bound)
        program, = (row for row in runtime_registry.programs_for_oracle(record.oracle_id)
                    if UPKEEP_EXILE_TYPE_TOKENS_CAPABILITY in row.capability_dependencies)
        for mutation in (
            {"event_condition": None},
            {"effects": ({**program.effects[0], "count": 3},)},
            {"effects": ({**program.effects[0], "duration": "until_end_of_next_turn"},)},
        ):
            with self.subTest(mutation=mutation):
                refused = bind_semantic_program_runtime(replace(program, **mutation),
                                                         capability_registry=self.registry, profile=PROFILE)
                self.assertFalse(refused["strict"], refused)
        dependencies = tuple(dep for dep in program.capability_dependencies if dep != UPKEEP_EXILE_TYPE_TOKENS_CAPABILITY)
        omitted = replace(program, capability_dependencies=dependencies,
                          capability_closure=self.registry.closure(dependencies, profile=PROFILE).to_dict())
        refused = bind_semantic_program_runtime(omitted, capability_registry=self.registry, profile=PROFILE)
        self.assertIn("capability:undeclared_runtime_dependency:" + UPKEEP_EXILE_TYPE_TOKENS_CAPABILITY,
                      refused["blockers"])
        with patch("quorune.compiler.impulse_access_templates.upkeep_exile_type_tokens_trigger_result", return_value=None):
            omitted = compile_oracle_card(record, capability_registry=self.registry, capability_profile=PROFILE)
            self.assertTrue(omitted.material_residuals)

    def test_mixed_upkeep_exile_creates_dinosaur_then_treasure_and_enables_paid_play(self):
        game, source, land, spell = self.scene(69_603_021, "Island", "Unsummon")
        bounce = self.add(game.engine, "Unsummon", seat="B", zone="hand")
        other = self.add(game.engine, "Grizzly Bears", seat="C")
        self.add(game.engine, "Island", seat="B")
        secret = self.add(game.engine, "Grizzly Bears", seat="D", zone="hand", ref="unrelated-upkeep-private")
        self.assertTrue({"flying", "first strike"}.issubset(game.engine._combat_keywords(source)))
        self.start_upkeep(game)
        self.assertEqual(1, self.trigger_count(game, source))
        self.cast(game, "B", bounce, [source.ref])
        self.resolve_top(game)
        self.assertEqual("hand", game.state.cards[source.object_id].zone)
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        tokens = self.tokens(game)
        self.assertEqual([{"dinosaur"}, {"treasure"}], [kinds for kinds, _card in tokens])
        dinosaur = tokens[0][1]
        self.assertEqual((3, 1), tuple(game.engine._numeric_stat(dinosaur.object_id, name)
                                       for name in ("power", "toughness")))
        self.assertEqual(["R"], game.engine._effective_card_data(dinosaur)["colors"])
        self.assertNotIn(secret.ref, str(game.packet("pilot:A", full=True)))
        self.assertNotIn("play-land:" + land.ref, self.actions_for_a(game))
        for card in (land, spell):
            current = game.state.cards[card.object_id]
            self.assertEqual("exile", current.zone)
            self.assertFalse(current.annotations["temporary_play_permission"]["without_mana_cost"])
        self.until(game, lambda current: current.state.phase == "precombat_main")
        self.assertIn("play-land:" + land.ref, self.actions_for_a(game))
        result = game.act("pilot:A", {"action_id": "play-land:" + land.ref})
        self.assertTrue(result.ok, result.summary)
        self.assertEqual("battlefield", game.state.cards[land.object_id].zone)
        self.priority(game, "A")
        offer = self.action(game, "A", spell)
        self.assertTrue(any(row["requirements"].get("U") == 1 for row in offer["cost_options"]))
        self.cast(game, "A", spell, [other.ref])
        self.assertIsNone(self.resolve(game))
        self.assertEqual("hand", game.state.cards[other.object_id].zone)
        self.replay(game, load=True)

    def test_same_kind_results_once_and_exile_play_respects_incarnation_and_cleanup(self):
        for index, (first, second, token) in enumerate((
            ("Island", "Generic Bound Plains", "dinosaur"),
            ("Unsummon", "Grizzly Bears", "treasure"),
        )):
            with self.subTest(token=token):
                game, source, left, untouched = self.scene(69_400_071 + index, first, second)
                pull = self.add(game.engine, "Pull from Eternity", seat="B", zone="hand")
                crypt = self.add(game.engine, "Tormod's Crypt", seat="B")
                self.add(game.engine, "Generic Bound Plains", seat="B")
                for card in (pull, crypt):
                    self.assert_closed(game, card)
                self.start_upkeep(game)
                self.assertIsNone(self.resolve(game))
                self.assertEqual([{token}], [kinds for kinds, _card in self.tokens(game)])
                first_id = game.state.cards[left.object_id].logical_object_id
                self.cast(game, "B", pull, [left.ref])
                self.resolve_top(game)
                self.assertEqual("graveyard", game.state.cards[left.object_id].zone)
                self.priority(game, "B")
                ability, = game.engine._activated_abilities(game.state.cards[crypt.object_id])
                result = game.act("pilot:B", {"action_id": f"activate:{crypt.ref}:{ability.ability_id}",
                                              "targets": ["A"], "pay": "auto"})
                self.assertTrue(result.ok, result.summary)
                self.resolve_top(game)
                current = game.state.cards[left.object_id]
                self.assertEqual("exile", current.zone)
                self.assertNotEqual(first_id, current.logical_object_id)
                self.assertNotIn("temporary_play_permission", current.annotations)
                self.assertIn("temporary_play_permission", game.state.cards[untouched.object_id].annotations)
                self.until(game, lambda current: current.state.active_player == "B" and current.state.step == "upkeep")
                self.assertEqual("exile", game.state.cards[untouched.object_id].zone)
                self.assertNotIn("temporary_play_permission", game.state.cards[untouched.object_id].annotations)
                self.assertEqual(0, self.trigger_count(game, source))
                self.replay(game, load=True)

    def test_competing_destination_replacements_resume_and_skip_the_redirected_type(self):
        from quorune.semantic_runtime import zone_replacements as replacements

        game, source, land, spell = self.scene(69_616_041, "Island", "Grizzly Bears")
        provider = self.add(game.engine, "Generic Bound Mentor", seat="B")
        original = replacements.collect_zone_change_replacement_effects
        handler = replacements.ZoneDestinationReplacementHandler()
        alternatives = []
        for destination in ("hand", "graveyard"):
            descriptor = {
                "handler_id": handler.handler_id, "schema_version": handler.schema_version, "event": handler.event,
                "condition": {"destination": "exile", "object_kind": "card", "owner_relation": "opponent"},
                "destination": destination, "counters": {},
            }
            effect = handler.source_replacement_effect(
                descriptor, source_ref=provider.ref, source_controller="B", component_id=destination,
            )
            alternatives.append(replace(effect, conditions={
                **effect.conditions, "object_ref": {"eq": land.ref},
            }))

        def add_fixture_choices(host, **scope):
            return (*original(host, **scope), *alternatives)

        with patch.object(replacements, "collect_zone_change_replacement_effects", side_effect=add_fixture_choices):
            self.start_upkeep(game)
            self.assertEqual(1, self.trigger_count(game, source))
            decision = self.resolve(game)
            self.assertEqual(("replacement.order", ["A"]), (decision.kind, decision.actors))
            self.assertEqual("library", game.state.cards[land.object_id].zone)
            self.assertEqual("library", game.state.cards[spell.object_id].zone)
            self.assertFalse(self.tokens(game))
            game = self.replay(game, load=True)
            option = next(row for row in game.packet("pilot:A", full=True)["decision"]["ctx"]["options"]
                          if row["id"] == alternatives[0].effect_id)
            result = game.act("pilot:A", {"action_id": "choose", "replacement": option["id"]})
            self.assertTrue(result.ok, result.summary)
            self.assertIsNone(self.resolve(game))
            self.assertEqual("hand", game.state.cards[land.object_id].zone)
            self.assertNotIn("temporary_play_permission", game.state.cards[land.object_id].annotations)
            self.assertEqual("exile", game.state.cards[spell.object_id].zone)
            self.assertIn("temporary_play_permission", game.state.cards[spell.object_id].annotations)
            self.assertEqual([{"treasure"}], [kinds for kinds, _card in self.tokens(game)])
            self.replay(game, load=True)


if __name__ == "__main__":
    unittest.main()



RELAY_SOURCE = "Sparkwheel Relay"
RELAY_SPELL = "Measure the Charge"
RELAY_UNTAP = "Reset the Gears"
RELAY_BOUNCE = "Lift the Apparatus"
RELAY_THEFT = "Borrow the Apparatus"
RELAY_HASTE = "Send the Spark"


def _relay_fixture_rows():
    def card(index, name, mana, body, *, creature=False):
        return {
            "oracle_id": f"00000000-0000-4000-8000-{0x873 + index:012x}",
            "name": name, "mana_cost": mana, "cmc": 1 if mana else 0,
            "type_line": "Artifact Creature \u2014 Construct" if creature else "Instant",
            "oracle_text": body, "power": "2" if creature else None,
            "toughness": "4" if creature else None, "colors": ["U"], "color_identity": ["U"],
            "layout": "normal", "released_at": "2026-01-01", "legalities": {"commander": "legal"},
        }

    return [
        card(0, RELAY_SOURCE, "{U}",
             "When this creature enters, you get {E}{E}.\n"
             f"Whenever you cast a spell from anywhere other than your hand, {RELAY_SOURCE} deals 1 damage to each opponent.\n"
             f"{{T}}, Pay {{E}}{{E}}: Exile the top card of your library. You may play it until you exile another card with {RELAY_SOURCE}.",
             creature=True),
        card(1, RELAY_SPELL, "{U}", "You gain 2 life."),
        card(2, RELAY_UNTAP, "{U}", "Untap target permanent."),
        card(3, RELAY_BOUNCE, "{U}", "Return target permanent to its owner's hand."),
        card(4, RELAY_THEFT, "{U}",
             "Gain control of target creature until end of turn. Untap that creature. It gains haste until end of turn."),
        card(5, RELAY_HASTE, "{U}", "Target creature gains haste until end of turn."),
    ]


class SourceSupersedingExilePlayTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        directory = Path(cls.temporary.name)
        fixture = directory / "original-source-linked-play.json"
        generic = json.loads((ROOT / "tests/fixtures/bound-effect-program-cards.json").read_text(encoding="utf-8"))
        fixture.write_text(json.dumps({
            **generic, "cards": [*generic["cards"][:2], *_relay_fixture_rows()], "rulings": [],
        }), encoding="utf-8")
        database = directory / "original-source-linked-play.sqlite3"
        build_fixture_database([fixture], database)
        cls.db = CardDatabase(database)
        cls.registry = load_default_capability_registry()
        commander = "Generic Bound Commander"
        cls.deck = DeckDefinition("Original source-linked exile witnesses", [
            DeckEntry(commander, 1, "commander"), DeckEntry("Generic Bound Plains", 30),
        ], [commander])

    def _library(self, game, seat, names):
        owner = ZoneTransitionOwner(game.engine)
        originals = tuple(game.state.players[seat].zones["library"])
        owner.move_cards_simultaneously(tuple((oid, "exile") for oid in originals), reason="original fixture", log=False)
        return tuple(reversed([
            self.add(game.engine, name, seat=seat, zone="library", ref=f"relay-{seat}-{index}")
            for index, name in enumerate(reversed(names))
        ]))

    @staticmethod
    def _permission(game, seat, card):
        from quorune.impulse_access import current_temporary_play_permission

        return current_temporary_play_permission(game.state, seat, game.state.cards[card.object_id])

    def _activate(self, game, seat, source):
        self.priority(game, seat)
        source = game.state.cards[source.object_id]
        actions = game.packet(f"pilot:{seat}", full=True)["decision"]["ctx"]["legal"]["actions"]
        action, = [row for row in actions if row["id"].startswith(f"activate:{source.ref}:")]
        energy = game.state.players[seat].energy
        result = game.act(f"pilot:{seat}", {"action_id": action["id"], "pay": "auto"})
        self.assertTrue(result.ok, result.summary)
        self.assertEqual(energy - 2, game.state.players[seat].energy)
        self.assertTrue(game.state.cards[source.object_id].tapped)
        return game.state.stack[-1]

    def _world(self, seed, names):
        game = self.session(seed)
        source = self.add(game.engine, RELAY_SOURCE, ref="relay-original")
        source.acquired_control_turn_count = -1
        library = self._library(game, "A", names)
        self.assert_closed(game, source)
        game.state.players["A"].energy = 10
        game.state.players["B"].energy = 6
        game.state.config.semantic_policy = "trusted_only"
        return game, source, library

    def test_source_link_grant_preserves_entry_and_cast_siblings_and_exact_energy_cost(self):
        from quorune.rules.source_superseding_exile_play import CAPABILITY, activation_price_is_exact

        card = self.db.lookup(RELAY_SOURCE, fuzzy=False)
        ir = compile_oracle_card(card, capability_registry=self.registry, capability_profile="commander_review")
        self.assertEqual("exact", ir.status, ir.material_residuals)
        entry, paid_nonhand, activate = ir.faces[0].nodes
        self.assertEqual(["place_player_counters", "damage_each_opponent"],
                         [entry.effects[0]["op"], paid_nonhand.effects[0]["op"]])
        self.assertIn(CAPABILITY, activate.capability_dependencies)
        self.assertTrue(activation_price_is_exact(activate.cost))
        for fields in ({"tap_source": False}, {"energy_payment": 1}, {"sacrifice_source": True},
                       {"mana": {**activate.cost["mana"], "GENERIC": 1}}):
            self.assertFalse(activation_price_is_exact({**activate.cost, **fields}))
        raw = json.loads(REGISTRY_PATH.read_text(encoding="utf-8"))
        for row in raw["capabilities"]:
            if row["id"] == CAPABILITY:
                row.update(status="blocked", blockers=["source play authority removed"])
        withdrawn = CapabilityRegistry(raw)
        withdrawn.mark_evidence_verified(self.registry.evidence_fingerprint)
        partial = compile_oracle_card(card, capability_registry=withdrawn, capability_profile="commander_review")
        self.assertEqual("partial", partial.status)
        self.assertTrue(all(node.exact for node in partial.faces[0].nodes[:2]))

    def test_original_source_supersedes_only_after_a_real_exile_and_exiled_spell_is_paid(self):
        game, source, (old, latest) = self._world(9118031, ("Generic Bound Plains", RELAY_SPELL))
        first_untap = self.add(game.engine, RELAY_UNTAP, zone="hand", ref="relay-untap-1")
        second_untap = self.add(game.engine, RELAY_UNTAP, zone="hand", ref="relay-untap-2")
        self.assert_closed(game, first_untap)
        self.prepare(game, mana={"U": 8})
        self.checkpoint(game)

        self._activate(game, "A", source)
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        self.assertIsNotNone(self._permission(game, "A", old))
        self.cast(game, "A", first_untap, [source.ref])
        self.assertIsNone(self.resolve(game))
        self._activate(game, "A", source)
        self.assertIsNone(self.resolve(game))
        self.assertIsNone(self._permission(game, "A", old))
        self.assertIsNotNone(self._permission(game, "A", latest))

        self.cast(game, "A", second_untap, [source.ref])
        self.assertIsNone(self.resolve(game))
        self._activate(game, "A", source)
        self.assertIsNone(self.resolve(game))
        self.assertEqual([], game.state.players["A"].zones["library"])
        self.assertIsNotNone(self._permission(game, "A", latest))
        self.priority(game, "A")
        paid, = [row for row in game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
                 if row["id"] == f"cast:{latest.ref}"]
        normal, = [option for option in paid["cost_options"] if option["id"] == "normal"]
        self.assertEqual(1, normal["requirements"]["U"])
        before = authoritative_state_hash(game.state)
        bad = game.act("pilot:A", {"action_id": paid["id"], "cost_option": "normal",
                                    "pay": "manual", "payment": {}})
        self.assertFalse(bad.ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        self.cast(game, "A", latest)
        self.assertIsNone(self.resolve(game))
        self.assertEqual("graveyard", game.state.cards[latest.object_id].zone)
        self.assertIsNone(self._permission(game, "A", latest))
        self.assertEqual(39, game.state.players["B"].life)
        self.replay(game, load=True)

    def test_original_source_departure_and_reentry_keep_old_grant_and_ordinary_land_play(self):
        game, source, (old, latest) = self._world(9118032, ("Generic Bound Plains", RELAY_SPELL))
        bounce = self.add(game.engine, RELAY_BOUNCE, seat="B", zone="hand")
        haste = self.add(game.engine, RELAY_HASTE, zone="hand")
        self.assert_closed(game, bounce)
        self.assert_closed(game, haste)
        game.state.players["B"].mana_pool["U"] = 2
        self.prepare(game, mana={"U": 4})
        self.checkpoint(game)
        previous = source.logical_object_id
        self._activate(game, "A", source)
        self.cast(game, "B", bounce, [source.ref])
        self.assertIsNone(self.resolve(game))
        self.assertEqual("hand", game.state.cards[source.object_id].zone)
        self.assertIsNotNone(self._permission(game, "A", old))
        self.cast(game, "A", game.state.cards[source.object_id])
        self.assertIsNone(self.resolve(game))
        current = game.state.cards[source.object_id]
        self.assertNotEqual(previous, current.logical_object_id)
        self.assertIsNotNone(self._permission(game, "A", old))
        self.cast(game, "A", haste, [current.ref])
        self.assertIsNone(self.resolve(game))
        self._activate(game, "A", current)
        self.assertIsNone(self.resolve(game))
        self.assertIsNotNone(self._permission(game, "A", old), "an old-incarnation grant must survive the new source")
        self.assertIsNotNone(self._permission(game, "A", latest))
        self.priority(game, "A")
        played = game.act("pilot:A", {"action_id": f"play-land:{old.ref}"})
        self.assertTrue(played.ok, played.summary)
        self.assertEqual("battlefield", game.state.cards[old.object_id].zone)
        self.replay(game, load=True)

    def test_same_source_with_a_new_controller_has_an_independent_play_grant(self):
        game, source, (old,) = self._world(9118033, (RELAY_SPELL,))
        (foreign,) = self._library(game, "B", ("Generic Bound Plains",))
        theft = self.add(game.engine, RELAY_THEFT, seat="B", zone="hand")
        self.assert_closed(game, theft)
        game.state.players["B"].mana_pool["U"] = 2
        self.prepare(game, mana={"U": 4})
        self.checkpoint(game)
        original = source.logical_object_id
        self._activate(game, "A", source)
        self.assertIsNone(self.resolve(game))
        self.cast(game, "B", theft, [source.ref])
        self.assertIsNone(self.resolve(game))
        self.assertEqual(("B", original), (game.state.cards[source.object_id].controller,
                                           game.state.cards[source.object_id].logical_object_id))
        self._activate(game, "B", source)
        self.assertIsNone(self.resolve(game))
        self.assertIsNotNone(self._permission(game, "A", old))
        self.assertIsNotNone(self._permission(game, "B", foreign))
        self.assertIsNone(self._permission(game, "B", old))
        self.assertIsNone(self._permission(game, "A", foreign))
        self.replay(game, load=True)

    def test_a_redirected_exile_does_not_revoke_the_previous_grant(self):
        game, source, (old, redirect) = self._world(9118034, (RELAY_SPELL, RELAY_SPELL))
        untap = self.add(game.engine, RELAY_UNTAP, zone="hand")
        self.prepare(game, mana={"U": 4})
        self.checkpoint(game)
        self._activate(game, "A", source)
        self.assertIsNone(self.resolve(game))
        self.cast(game, "A", untap, [source.ref])
        self.assertIsNone(self.resolve(game))
        self._activate(game, "A", source)
        original_move = ZoneTransitionOwner.move_cards_simultaneously

        def redirect_library_departure(owner, changes, **kwargs):
            remapped = [
                (oid, "hand" if oid == redirect.object_id and destination == "exile" else destination)
                for oid, destination in changes
            ]
            return original_move(owner, remapped, **kwargs)

        with patch.object(ZoneTransitionOwner, "move_cards_simultaneously", redirect_library_departure):
            self.assertIsNone(self.resolve(game))
        self.assertEqual("hand", game.state.cards[redirect.object_id].zone)
        self.assertIsNone(self._permission(game, "A", redirect))
        self.assertIsNotNone(self._permission(game, "A", old))


    def test_wrong_source_incarnation_mutant_is_killed_by_real_source_reentry(self):
        import quorune.rules.source_superseding_exile_play as owner

        original = owner._original_source
        identities = {}

        def remember_old_incarnation(host, actor, effect):
            identity = original(host, actor, effect)
            return identities.setdefault(identity.object_id, identity)

        with patch.object(owner, "_original_source", remember_old_incarnation):
            with self.assertRaisesRegex(AssertionError, "an old-incarnation grant must survive the new source"):
                self.test_original_source_departure_and_reentry_keep_old_grant_and_ordinary_land_play()
