from __future__ import annotations
import scenario_protocol_fixture as scenario
from quorune.rules.capabilities import read_capability_registry_document

from dataclasses import replace
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from common import ROOT, keep_all, make_session, pass_current, load_fixture_decks
from inherited_composition_fixture import InheritedNativeFixture
from test_delayed_public_exile_return_sets import RandomHandExileFixture
from native_database_fixture import native_database_teardown, bound_native_database_setup
from quorune.card_programs.binding import bind_semantic_program_runtime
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
from fixture_db_support import build_fixture_card_database, attach_fixture_db_deck
from card_setup_support import (
    make_default_test_session,
    register_fixture_card,
)


REGISTRY_PATH = ROOT / "quorune" / "rules" / "capability-registry.json"


def focused_card_database(directory: str) -> CardDatabase:
    return build_fixture_card_database(directory, "fixed-impulse-access.sqlite3", ('scryfall-exact-lists.json', 'fixed-impulse-access.json'))


class FixedImpulseAccessCompilerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.temporary = tempfile.TemporaryDirectory()
        cls.db = focused_card_database(cls.temporary.name)
        cls.capabilities = load_default_capability_registry()

    tearDownClass = native_database_teardown()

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
                value = read_capability_registry_document(REGISTRY_PATH)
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

        cls.mishra, cls.zimone = load_fixture_decks(cls.db)
        cls.capabilities = load_default_capability_registry()

    tearDownClass = native_database_teardown()

    def session(self, seed: int, *, players: int = 4):
        session = make_default_test_session(
            self,
            make_session_fn=make_session,
            players=players,
            seed=seed,
            auto_pass_empty=False,
            keep_all_fn=keep_all,
        )
        engine = session.engine
        engine.state.pending_trigger_batches.clear()
        engine.state.stack.clear()
        engine.state.priority_player = None
        engine.state.priority_passes = []
        session.commands.clear()
        session.decisions.clear()
        return session

    def register(self, engine, *records) -> None:
        register_fixture_card(
            self, engine, *records, register_fn=register_generated_programs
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
        self.register(engine, self.db.lookup("Fixed Impulse Spark"))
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

        played = scenario.accepted_action(self, session.act,
            "pilot:A",
            {"action_id": f"play-land:{land.ref}"},
        )
        self.assertEqual("battlefield", land.zone)
        self.assertEqual(0, engine.state.players["A"].land_plays_remaining)
        self.assertNotIn("temporary_play_permission", land.annotations)

        self.issue_main_priority(engine)
        cast = scenario.accepted_action(self, session.act,
            "pilot:A",
            {
                "action_id": f"cast:{spell.ref}",
                "pay": "manual",
                "payment": {"C": 4},
            },
        )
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
        self.register(engine, self.db.lookup("Blazing Crescendo"))
        engine.state.players["A"].mana_pool.update({"C": 1, "R": 1})
        self.issue_main_priority(engine)
        action = next(
            row
            for row in self.legal_actions(session)
            if row["id"] == f"cast:{spell.ref}"
        )
        self.assertIn(target.ref, action["target_schema"]["legal_refs"])
        cast = scenario.accepted_action(self, session.act,
            "pilot:A",
            {
                "action_id": action["id"],
                "targets": [target.ref],
                "pay": "manual",
                "payment": {"C": 1, "R": 1},
            },
        )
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

    setUpClass = bound_native_database_setup(
        filename="upkeep-exile-types.sqlite3",
        sources=(
            "bound-effect-program-cards.json",
            "event-damage-source-cards.json",
            "upkeep-exile-type-tokens-cards.json",
        ),
        deck_name="Upkeep exile types",
    )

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
            action = scenario.accepted_action(self, game.act, principal, {"action_id": "discard", "cards": cards})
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
        for mutation_index, mutation in enumerate((
            {"event_condition": None},
            {"effects": ({**program.effects[0], "count": 3},)},
            {"effects": ({**program.effects[0], "duration": "until_end_of_next_turn"},)},
        )):
            with self.subTest(mutation_index=mutation_index):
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
        result = scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "play-land:" + land.ref})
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


class CurrentResultImpulseNativeTests(InheritedNativeFixture, unittest.TestCase):
    SOURCE = "Ember Quay Survey"
    SPELL = "Tideward Greeting"

    @classmethod
    def setUpClass(cls):
        import json
        from pathlib import Path
        from tempfile import TemporaryDirectory


        cls.temporary = TemporaryDirectory()
        directory = Path(cls.temporary.name)
        rows = [
            {
                "oracle_id": "00000000-0000-4000-8000-000000003422",
                "name": cls.SOURCE, "mana_cost": "{R}", "cmc": 1,
                "type_line": "Sorcery", "colors": ["R"], "color_identity": ["R"],
                "oracle_text": "Exile the top two cards of your library. You may play cards exiled "
                "this way until the end of your next turn.\nYou may play an additional land this turn.",
            },
            {
                "oracle_id": "00000000-0000-4000-8000-000000003423",
                "name": cls.SPELL, "mana_cost": "{1}", "cmc": 1,
                "type_line": "Instant", "colors": [], "color_identity": [], "oracle_text": "You gain 1 life.",
            },
        ]
        fixture = directory / "next-turn-current-result-impulse.json"
        fixture.write_text(json.dumps({"schema_version": 1, "rulings": [], "cards": [
            {**row, "layout": "normal", "keywords": [], "released_at": "2026-01-01",
             "legalities": {"commander": "legal"}}
            for row in rows
        ]}), encoding="utf-8")
        database = directory / "next-turn-current-result-impulse.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures/bound-effect-program-cards.json", fixture], database)
        attach_fixture_db_deck(cls, database, 'Original next-turn impulse')

    def test_current_result_is_the_exiled_pair_and_keeps_normal_costs_through_replay(self):
        from quorune.impulse_access import current_temporary_play_permission

        game = self.session(342201)
        source = self.add(game.engine, self.SOURCE, zone="hand", ref="quay-survey")
        unrelated = self.add(game.engine, self.SPELL, zone="exile", ref="unrelated-impulse")
        bottom = self.add(game.engine, self.SPELL, zone="library", ref="third-impulse")
        middle = self.add(game.engine, "Generic Bound Plains", zone="library", ref="impulse-land")
        top = self.add(game.engine, self.SPELL, zone="library", ref="impulse-spell")
        scenario.prepare_checkpoint(self, game, source, mana={"R": 1, "C": 1})
        self.cast(game, "A", source)
        self.assertIsNone(self.resolve(game))
        game = self.replay(game, load=True)
        for arrived in (top, middle):
            card = game.state.cards[arrived.object_id]
            self.assertEqual("exile", card.zone)
            permission = current_temporary_play_permission(game.state, "A", card)
            self.assertIsNotNone(permission)
            self.assertEqual("until_end_of_next_turn", permission["duration"])
            self.assertEqual(game.state.players["A"].turns_begun + 1, permission["expires_at_turns_begun"])
            self.assertTrue(permission["allow_land"])
            self.assertTrue(permission["allow_spell"])
            self.assertFalse(permission["without_mana_cost"])
            self.assertIsNone(current_temporary_play_permission(game.state, "B", card))
        self.assertEqual("library", game.state.cards[bottom.object_id].zone)
        self.assertIsNone(current_temporary_play_permission(
            game.state, "A", game.state.cards[unrelated.object_id],
        ))
        prior_life = game.state.players["A"].life
        self.cast(game, "A", game.state.cards[top.object_id])
        self.assertIsNone(self.resolve(game))
        self.assertEqual(prior_life + 1, game.state.players["A"].life)
        self.assertEqual(0, game.state.players["A"].mana_pool.get("C", 0))
        self.replay(game, load=True)


class RandomHandExilePermissionTests(RandomHandExileFixture, unittest.TestCase):
    def grant(self, game, card, seat="A"):
        from quorune.rules.random_hand_exile_cast import current_permission

        return current_permission(game.state, seat, game.state.cards[card.object_id])

    def cast_ids(self, game, seat="A"):
        return {a["id"] for a in self.actions(game, seat) if a["id"].startswith(("cast:", "play-land:"))}

    def test_randomexile_activator_vs_owner_and_source_control(self):
        game, source, (card,) = self.scene("Lightning Bolt")
        self.activate(game, source)
        game.engine.change_control(source.object_id, "D", reason="Steal enchantment in response")
        self.assertIsNone(self.resolve(game))
        self.assertEqual(["A"], [s for s in "ABCD" if self.grant(game, card, s)])
        self.assertIn("cast:" + card.ref, self.cast_ids(game))

    def test_randomexile_copied_ability_different_controller(self):
        game, source, (card,) = self.scene("Lightning Bolt")
        other = self.add(game.engine, "Divination", zone="hand", seat="D")
        for oid in tuple(game.state.players["D"].zones["hand"]):
            if oid != other.object_id:
                game.engine.move_card(oid, "library", log=False)
        self.copy_activation(game, self.activate(game, source), target="D")
        self.assertIsNone(self.resolve(game))
        self.assertEqual(["A"], [s for s in "ABCD" if self.grant(game, card, s)])
        self.assertEqual(["C"], [s for s in "ABCD" if self.grant(game, other, s)])

    def test_randomexile_source_blink_or_removal(self):
        for blink in (False, True):
            game, source, (card,) = self.scene("Lightning Bolt")
            self.activate(game, source)
            game.engine.move_card(source.object_id, "exile", reason="Remove the source")
            if blink:
                game.engine.move_card(source.object_id, "battlefield", reason="New incarnation")
            self.assertIsNone(self.resolve(game))
            self.assertIsNotNone(self.grant(game, card))
            self.end_trigger(game)
            self.assertIsNone(self.resolve(game))
            self.assertIn(card.object_id, game.state.players["B"].zones["hand"])

    def test_randomexile_permission_tracks_one_incarnation(self):
        from types import SimpleNamespace
        from quorune.rules.random_hand_exile_cast import (
            DELAYED_MARKER, PERMISSION, ExileReceipt, ExiledObjectIdentity, commit_cast, current_permission,
        )

        card = CardInstance(object_id="oid", ref="obj", owner="B", controller="B", zone="exile",
                            oracle_id="test", printed_name="Same printing")
        receipt = ExileReceipt(ExiledObjectIdentity("oid", "obj", card.logical_object_id), "A", "B", "S1")
        trigger = SimpleNamespace(ref="DT1", active=True, condition={DELAYED_MARKER: 1}, event_kind="step.begin",
                                  controller="A", once=True, expires_turn_sequence=None, referred_object_ids=["oid"],
                                  stack_template={"context": {"dynamic_effects": [receipt.delayed_effect()]}})
        card.annotations[PERMISSION] = {"delay": "DT1", "receipt": receipt.to_dict()}
        players = {seat: SimpleNamespace(in_game=True, zones={"exile": ["oid"] if seat == "B" else []})
                   for seat in "ABC"}
        state = SimpleNamespace(cards={"oid": card}, players=players, delayed_triggers=[trigger])
        self.assertTrue(current_permission(state, "A", card)["without_mana_cost"])
        self.assertIsNone(current_permission(state, "B", card))
        raw = card.annotations[PERMISSION]
        for field, wrong in (("owner", "C"), ("controller", "C"), ("schema_version", True), ("activation", "S2")):
            card.annotations[PERMISSION] = {**raw, "receipt": {**raw["receipt"], field: wrong}}
            self.assertIsNone(current_permission(state, "A", card))
        card.annotations[PERMISSION] = raw
        trigger.active = False
        self.assertTrue(current_permission(state, "A", card)["without_mana_cost"])
        trigger.active = True
        commit_cast(state, "C", card)
        self.assertTrue(trigger.active)
        card.zone_change_counter += 1
        self.assertIsNone(current_permission(state, "A", card))
        card.zone_change_counter -= 1
        commit_cast(state, "A", card)
        self.assertFalse(trigger.active)
        self.assertIsNone(current_permission(state, "A", card))

    def test_randomexile_sibling_grants_and_same_printing(self):
        game, source, pair = self.scene("Lightning Bolt", "Lightning Bolt", mana={"U": 2, "C": 6})
        for _ in range(2):
            self.activate(game, source)
            self.assertIsNone(self.resolve(game))
        self.assertTrue(all(self.grant(game, c) for c in pair))
        self.cast(game, "A", pair[0], ["B"])
        self.assertIsNone(self.resolve(game))
        self.assertIsNone(self.grant(game, pair[0]))
        self.assertIsNotNone(self.grant(game, pair[1]))
        self.assertEqual(1, sum(t.active for t in game.state.delayed_triggers))

    def test_randomexile_countered_return_keeps_permission(self):
        game, _, card = self.settled(permanents=(("Island", "C"),))
        counter = self.add(game.engine, "Stifle", seat="C", zone="hand")
        item = self.end_trigger(game)
        self.cast(game, "C", counter, [item.ref])
        self.assertIsNone(self.resolve(game))
        self.until(game, lambda g: g.state.active_player == "B" and g.state.step == "end_step")
        self.assertFalse(game.state.stack)
        self.assertIn("cast:" + card.ref, self.cast_ids(game))
        self.assertFalse(any(t.active for t in game.state.delayed_triggers))

    def test_randomexile_sorcery_waits_for_legal_priority(self):
        game, _, card = self.settled("Divination")
        self.assertIn("cast:" + card.ref, self.cast_ids(game))
        self.end_trigger(game)
        self.assertNotIn("cast:" + card.ref, self.cast_ids(game))
        self.reject(game, "A", {"action_id": "cast:" + card.ref, "pay": "auto"})

    def test_randomexile_instant_in_response_to_return(self):
        game, _, card = self.settled()
        self.end_trigger(game)
        self.assertIn("cast:" + card.ref, self.cast_ids(game))
        self.cast(game, "A", card, ["D"])
        self.assertEqual(["triggered_ability", "spell"], [item.kind for item in game.state.stack])
        self.assertIsNone(self.resolve(game))
        self.assertIn(card.object_id, game.state.players["B"].zones["graveyard"])

    def test_randomexile_no_land_or_timing_override(self):
        game, _, card = self.settled("Bala Ged Recovery // Bala Ged Sanctuary")
        grant = self.grant(game, card)
        self.assertTrue(grant["allow_spell"])
        self.assertFalse(grant["allow_land"])
        self.assertNotIn("play-land:" + card.ref, self.cast_ids(game))
        self.reject(game, "A", {"action_id": "play-land:" + card.ref})

    def test_randomexile_without_mana_and_x_zero(self):
        game, _, card = self.settled("Blaze")
        self.assertEqual(0, sum(game.state.players["A"].mana_pool.values()))
        command = {"action_id": "cast:" + card.ref, "targets": ["B"], "pay": "auto"}
        self.reject(game, "A", {**command, "x": 3})
        scenario.accepted_action(self, game.act, "pilot:A", {**command, "x": 0})
        self.assertEqual(0, game.state.stack[-1].x_value)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(40, game.state.players["B"].life)

    def test_randomexile_additional_costs_kicker_and_taxes(self):
        game, _, card = self.settled("Burst Lightning", mana={"C": 8, "U": 1},
                                     permanents=(("Thalia, Guardian of Thraben", "D"),))
        offer = self.action(game, "A", card)
        options = offer["cost_options"]
        self.assertEqual({1, 5}, {sum(row["requirements"].values()) for row in options})
        kicked, = [row for row in options if sum(row["requirements"].values()) == 5]
        scenario.accepted_action(self, game.act, "pilot:A", {
            "action_id": offer["id"], "cost_option": kicked["id"], "targets": ["B"], "pay": "auto",
        })
        self.assertEqual(0, sum(game.state.players["A"].mana_pool.values()))
        self.assertIsNone(self.resolve(game))
        self.assertEqual(36, game.state.players["B"].life)

    def test_randomexile_conflicting_alternatives_and_restrictions(self):
        game, _, card = self.settled(mana={"R": 4, "U": 1})
        self.assertEqual(1, game.state.players["A"].mana_pool["R"])
        self.assertFalse(self.grant(game, card)["allows_other_spell_costs"])
        for option in ("flashback", "overload", "escape"):
            self.reject(game, "A", {"action_id": "cast:" + card.ref, "cost_option": option,
                                    "targets": ["C"], "pay": "auto"})
        offer = self.action(game, "A", card)
        free, = [row for row in offer["cost_options"] if row["id"] == "without_mana_cost"]
        self.assertEqual(0, sum(free["requirements"].values()))
        scenario.accepted_action(self, game.act, "pilot:A", {
            "action_id": offer["id"], "cost_option": free["id"], "targets": ["C"], "pay": "manual", "payment": {},
        })
        self.assertEqual(1, game.state.players["A"].mana_pool["R"])

    def test_randomexile_cast_stack_owner_and_resolution(self):
        game, _, card = self.settled()
        self.cast(game, "A", card, ["C"])
        item, = game.state.stack
        self.assertEqual(("A", "B", "stack"), (item.controller, game.state.cards[item.card_object_id].owner,
                                              game.state.cards[item.card_object_id].zone))
        self.assertIsNone(self.resolve(game))
        self.assertIn(card.object_id, game.state.players["B"].zones["graveyard"])
        self.assertFalse(any(t.active for t in game.state.delayed_triggers))
        self.replay(game)

    def test_randomexile_countered_spell_not_returned(self):
        game, _, card = self.settled(permanents=(("Island", "C"), ("Island", "C")))
        counter = self.add(game.engine, "Counterspell", seat="C", zone="hand")
        self.cast(game, "A", card, ["D"])
        self.cast(game, "C", counter, [game.state.stack[-1].ref])
        self.assertIsNone(self.resolve(game))
        self.until(game, lambda g: g.state.step == "end_step")
        self.assertEqual(40, game.state.players["D"].life)
        self.assertFalse(game.state.stack)
        self.assertIn(card.object_id, game.state.players["B"].zones["graveyard"])

    def test_randomexile_cancelled_offer_and_failed_payment(self):
        game, _, card = self.settled(permanents=(("Thalia, Guardian of Thraben", "D"),))
        self.assertIsNotNone(self.grant(game, card))
        self.reject(game, "A", {"action_id": "cast:" + card.ref, "pay": "auto", "targets": ["C"]})
        self.assertIsNotNone(self.grant(game, card))
        self.end_trigger(game)
        self.assertIsNone(self.resolve(game))
        self.assertIn(card.object_id, game.state.players["B"].zones["hand"])

    def test_randomexile_forged_or_wrong_seat_grant(self):
        from quorune.rules.random_hand_exile_cast import instruction
        from quorune.semantic_runtime.context import ReadOnlyHandlerContext, SemanticNodeError, SemanticSourceContext
        from quorune.semantic_runtime.random_hand_look import RevealRandomHandCardHandler, RevealRandomHandCardIntent

        context = ReadOnlyHandlerContext.from_sequences(
            actor="A", default_reason="test", seats="ABC", active_seats="ABC", apnap_order="ABC",
            source=SemanticSourceContext("S1", "source", "source@0", "enchantment"),
        )
        handler = RevealRandomHandCardHandler()
        intent, = handler.lower(instruction("B"), context).intents
        self.assertIsInstance(intent, RevealRandomHandCardIntent)
        for forged in ({"index": 0}, {"amount": 2}, {"result": "object"}, {"owner": "A"},
                       {"actor": "C"}, {"schema_version": True}, {"delay": {}}, {"player": "A"},
                       {"player": "spectator"}, {"grant": True}, {"source": "wrong"}):
            with self.subTest(fields=forged), self.assertRaises(SemanticNodeError):
                handler.lower({**instruction("B"), **forged}, context)

    def test_randomexile_stale_cast_and_duplicate_continuation(self):
        game, source, (card,) = self.scene("Lightning Bolt")
        choices, effects = self.replacement_choices(source, card)
        with choices:
            self.activate(game, source)
            self.assertEqual("replacement.order", self.resolve(game).kind)
            command = {"action_id": "choose", "replacement": effects[0].effect_id}
            self.reject(game, "A", command)
            self.reject(game, "B", {**command, "replacement": "invalid"})
            scenario.accepted_action(self, game.act, "pilot:B", command)
            self.reject(game, "B", command)
            self.assertEqual(1, len(self.reveals(game)))
        game, _, card = self.settled()
        command = {"action_id": self.action(game, "A", card)["id"], "targets": ["C"], "pay": "auto"}
        self.cast(game, "A", card, ["C"])
        self.reject(game, "A", command)

    def test_randomexile_invalid_choice_atomic_rollback(self):
        from quorune.rules import random_hand_exile_cast as random_exile

        game, source, (card,) = self.scene("Lightning Bolt")
        self.activate(game, source)
        for _ in range(3):
            scenario.accepted_action(self, game.act, game.pending_principals()[0], {"action_id": "pass"})
        actor = game.pending_principals()[0]
        original = random_exile.resolve_revealed_card

        def fault(*args):
            original(*args)
            raise GameRuleError("Deliberate failure after exile")

        with patch.object(random_exile, "resolve_revealed_card", side_effect=fault) as failure:
            self.reject(game, actor.split(":")[1], {"action_id": "pass"})
            failure.assert_called_once()
        self.assertFalse(self.reveals(game))
        self.assertFalse(game.state.delayed_triggers)
        self.assertIn(card.object_id, game.state.players["B"].zones["hand"])
        self.assertIsNone(self.resolve(game))
        self.assertEqual(card.ref, self.reveals(game)[0].details["object"])
        self.assertIsNotNone(self.grant(game, card))


class ControlledDeathCastTests(InheritedNativeFixture, unittest.TestCase):
    from test_qualified_public_history import QualifiedPublicHistoryNativeTests as _HistoryFixture

    until = _HistoryFixture.until
    SOURCE = "Rundvelt Hordemaster"
    ORACLE = "1e080c7d-102c-4d28-bcb9-62b36d400d13"
    CAPABILITY = "trigger.goblin_dies.exile_top_goblin_creature_cast_next_turn"

    @classmethod
    def setUpClass(cls):
        from fixture_db_support import verified_original_fixture

        cls.temporary = tempfile.TemporaryDirectory()
        root = ROOT / "tests/fixtures"
        path = Path(cls.temporary.name)
        subset, cls.original = verified_original_fixture(
            root / "pinned-ci-backfill-part-01-cards.json", path, cls.SOURCE, cls.ORACLE,
        )
        db = path / "controlled-death.sqlite3"
        build_fixture_database([
            root / "bound-effect-program-cards.json", root / "chosen-type-event-cards.json",
            root / "changeling-characteristics-cards.json", root / "upkeep-exile-type-tokens-cards.json",
            subset,
        ], db)
        attach_fixture_db_deck(cls, db, "Controlled deaths and temporary spells")

    def _reject(self, game, seat, command):
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:" + seat, command).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))

    def _death(self, game, source, *, red=0):
        murder = self.add(game.engine, "Murder", zone="hand")
        scenario.prepare_checkpoint(self, game, source, mana={"B": 2, "C": 1, "R": red})
        self.cast(game, "A", murder, [source.ref])
        self.resolve_top(game)
        self.assertEqual(1, self.trigger_count(game, source))
        self.assertIsNone(self.resolve(game))

    def test_original_death_cast_contract_and_withdrawal(self):
        import os
        from scripts.build_test_database import export_fixture
        from scripts.compact_ci_dependencies import read_card_fixture

        record = self.db.by_oracle_id(self.ORACLE)
        self.assertEqual(self.SOURCE, record.name)
        self.assertFalse(record.faces)
        self.assertEqual(("1", "1", "{1}{R}"), (record.power, record.toughness, record.mana_cost))
        ruling, = self.db.rulings(record)
        self.assertEqual(("2022-09-09", "wotc"), (ruling.published_at, ruling.source))
        self.assertEqual("If Rundvelt Hordemaster and one or more other Goblins you control die at the same "
                         "time, its ability will trigger once for each of them.", ruling.comment)
        if pinned := os.environ.get("QUORUNE_PINNED_CARD_DB"):
            out = Path(self.temporary.name) / "pinned-death.json"
            export_fixture(Path(pinned), out, [], [self.SOURCE])
            subset = read_card_fixture(out)
            for key in ("cards", "rulings"):
                self.assertEqual(self.original[key], subset[key])
        ir = self.assert_requires_capability(self.ORACLE, self.CAPABILITY)
        self.assert_shared_capability_required(self.ORACLE, "zone.impulse_access.fixed")
        self.assert_shared_capability_required(self.ORACLE, "trigger.event.normalized_zone_change")
        self.assertNotEqual("exact", compile_oracle_card(record, capability_registry=None).status)
        anthem, death = ir.faces[0].nodes
        self.assertEqual("continuous-fixed-query-anthem-v2", anthem.template_id)
        self.assertEqual("permanent.graveyard", death.event)
        self.assertTrue(anthem.lowerable and death.lowerable)
        bound, semantics = register_card(self.db, self.registry, self.SOURCE)
        self.assertTrue(bound["strict_capability_ready"], bound)
        program, = [p for p in semantics.programs_for_oracle(self.ORACLE)
                    if self.CAPABILITY in p.capability_dependencies]
        for mutation in ({"event_condition": None}, {"event": "permanent.leave"}, {"target_schema": {}},
                         {"effects": [{**program.effects[0], "duration": "until_end_of_turn"}]},
                         {"effects": [{**program.effects[0], "count": True}]},
                         {"effects": [{**program.effects[0], "count": 2}]},
                         {"effects": [{**program.effects[0], "player": "$context.controller"}]}):
            with self.subTest(mutation=mutation):
                result = bind_semantic_program_runtime(replace(program, **mutation),
                                                       capability_registry=self.registry, profile=PROFILE)
                self.assertFalse(result["strict"], result)
        deps = tuple(k for k in program.capability_dependencies if k != self.CAPABILITY)
        changed = replace(program, capability_dependencies=deps,
                          capability_closure=self.registry.closure(deps, profile=PROFILE).to_dict())
        refused = bind_semantic_program_runtime(changed, capability_registry=self.registry, profile=PROFILE)
        self.assertIn("capability:undeclared_runtime_dependency:" + self.CAPABILITY, refused["blockers"])
        for variant in ("another Goblin an opponent controls", "one or more Goblins you control"):
            modified = replace(record, oracle_text=record.oracle_text.replace("another Goblin you control", variant))
            result = compile_oracle_card(modified, capability_registry=self.registry)
            self.assertFalse(any(self.CAPABILITY in n.capability_dependencies for n in result.faces[0].nodes))

    def test_simultaneous_deaths_anthem_paid_cast_and_replay(self):
        game = self.session(999101)
        source = self.add(game.engine, self.SOURCE)
        own = self.add(game.engine, "Raging Goblin", ref="own-goblin")
        foreign = self.add(game.engine, "Raging Goblin", seat="B", ref="opposing-goblin")
        other = self.add(game.engine, "Grizzly Bears")
        private = self.add(game.engine, "Tarfire", seat="D", zone="hand", ref="hidden-spell")
        wipe = self.add(game.engine, "Wrath of God", zone="hand")
        third = self.add(game.engine, "Raging Goblin", zone="library", ref="death-third")
        kindred = self.add(game.engine, "Tarfire", zone="library", ref="death-kindred")
        castable = self.add(game.engine, "Raging Goblin", zone="library", ref="death-creature")
        scenario.prepare_checkpoint(self, game, source, wipe, mana={"W": 2, "C": 2, "R": 1})
        for obj, expected in ((source, 1), (own, 2), (foreign, 1), (other, 2)):
            self.assertEqual((expected, expected), tuple(game.engine._numeric_stat(obj.object_id, field)
                                                        for field in ("power", "toughness")))
        self.cast(game, "A", wipe)
        self.assertEqual("trigger.order", self.resolve(game).kind)
        triggers = game.packet("pilot:A", full=True)["decision"]["ctx"]["triggers"]
        self.assertEqual(2, len(triggers), "one trigger for each matching death")
        order = {"action_id": "order", "triggers": [row["id"] for row in triggers]}
        self._reject(game, "B", order)
        self._reject(game, "A", {**order, "triggers": order["triggers"][:1]})
        game = self.replay(game, load=True)
        scenario.accepted_action(self, game.act, "pilot:A", order)
        self.resolve_top(game)
        self.assertEqual("exile", game.state.cards[castable.object_id].zone)
        self.assertEqual("library", game.state.cards[kindred.object_id].zone)
        for seat in "BCD":
            packet = json.dumps(game.packet("pilot:" + seat, full=True))
            self.assertIn(castable.ref, packet)
            self.assertNotIn(kindred.ref, packet)
        self.priority(game, "A")
        cast = {"action_id": "cast:" + castable.ref, "pay": "auto"}
        self._reject(game, "A", cast)
        self.assertIsNone(self.resolve(game))
        self.assertEqual("library", game.state.cards[third.object_id].zone)
        self.assertEqual("exile", game.state.cards[kindred.object_id].zone)
        self.assertNotIn("temporary_play_permission", game.state.cards[kindred.object_id].annotations)
        self.assertNotIn(private.ref, json.dumps(game.packet("pilot:A", full=True)))
        self._reject(game, "A", {"action_id": "cast:" + kindred.ref, "targets": ["C"], "pay": "auto"})
        self._reject(game, "C", cast)
        self._reject(game, "A", {**cast, "pay": "manual", "payment": {}})
        game = self.replay(game, load=True)
        offer = self.action(game, "A", game.state.cards[castable.object_id])
        self.assertTrue(any(option["requirements"].get("R") == 1 for option in offer["cost_options"]))
        scenario.accepted_action(self, game.act, "pilot:A", cast)
        self.assertEqual(0, game.state.players["A"].mana_pool.get("R", 0))
        self.assertIsNone(self.resolve(game))
        self.assertEqual("battlefield", game.state.cards[castable.object_id].zone)
        self.assertNotIn("temporary_play_permission", game.state.cards[castable.object_id].annotations)
        self.replay(game, load=True)

    def test_death_exiles_ineligible_and_handles_empty_library(self):
        for idx, name in enumerate(("Grizzly Bears", "Tarfire", "Generic Bound Plains", None)):
            with self.subTest(name=name):
                game = self.session(999201 + idx)
                source = self.add(game.engine, self.SOURCE)
                if name:
                    top = self.add(game.engine, name, zone="library", ref="ineligible-top")
                else:
                    FixedImpulseAccessRuntimeTests.clear_library(game.engine, "A")
                self._death(game, source, red=1)
                if name:
                    arrived = game.state.cards[top.object_id]
                    self.assertEqual("exile", arrived.zone)
                    self.assertNotIn("temporary_play_permission", arrived.annotations, "ineligible arrival")
                    self._reject(game, "A", {"action_id": "play-land:" + arrived.ref})
                else:
                    self.assertFalse(game.state.players["A"].zones["exile"])
                    self.assertTrue(game.state.players["A"].in_game)
                self.replay(game, load=True)

    def test_death_cast_no_free_mana_and_next_turn_expiry(self):
        from quorune.impulse_access import current_temporary_play_permission

        from quorune.errors import GameRuleError
        from quorune.impulse_access_model import GOBLIN_DEATH_CAST_VERSION, ImpulseAccessDuration
        from quorune.rules import impulse_spawn_settlement as settlement
        from quorune.rules.committed_quantity_followups import CommittedQuantityFollowup
        from quorune.semantic_runtime.permanent_and_zone_intents import ImpulseAccessIntent

        game = self.session(999301)
        source = self.add(game.engine, self.SOURCE)
        top = self.add(game.engine, "Raging Goblin", zone="library", ref="next-turn-top")
        resolve = settlement.resolve_impulse_intent_with_delayed_settlement
        detached = ImpulseAccessIntent(
            actor="A", player="A", count=1, duration=ImpulseAccessDuration.END_OF_NEXT_TURN,
            reason="death without a resolving trigger", schema_version=GOBLIN_DEATH_CAST_VERSION,
        )
        before = authoritative_state_hash(game.state)
        with self.assertRaisesRegex(GameRuleError, "resolving graveyard occurrence"):
            resolve(game.engine, detached)
        self.assertEqual(before, authoritative_state_hash(game.state))

        committed = []

        def observe(host, intent):
            player, result = resolve(host, intent)
            if intent.schema_version == GOBLIN_DEATH_CAST_VERSION:
                committed.append((player, result))
            return player, result

        with patch.object(settlement, "resolve_impulse_intent_with_delayed_settlement", observe):
            self._death(game, source)
        self.assertEqual(1, len(committed))
        player, result = committed[0]
        self.assertEqual("A", player)
        self.assertIsInstance(result, CommittedQuantityFollowup)
        self.assertEqual((), result.effects)
        cast = {"action_id": "cast:" + top.ref, "pay": "auto"}
        self._reject(game, "A", cast)
        arrived = game.state.cards[top.object_id]
        grant = current_temporary_play_permission(game.state, "A", arrived)
        self.assertIsNotNone(grant)
        self.assertFalse(grant["without_mana_cost"] or grant["allow_land"])
        self.assertTrue(grant["allow_spell"])
        self.assertIsNone(current_temporary_play_permission(game.state, "B", arrived))
        for mutation in ({"allow_land": True}, {"without_mana_cost": True},
                         {"duration": "until_end_of_turn"}, {"goblin_creature_cast_exile_incarnation": "stale"}):
            self.assertFalse(temporary_play_permission_is_current(game.state, "A", arrived, {**grant, **mutation}))
        turn = game.state.players["A"].turns_begun
        self.until(game, lambda s: s.state.active_player == "A" and s.state.players["A"].turns_begun == turn + 1
                   and s.state.phase == "precombat_main")
        self.assertIsNotNone(current_temporary_play_permission(game.state, "A", game.state.cards[top.object_id]))
        game = self.replay(game, load=True)
        self.until(game, lambda s: s.state.active_player == "B")
        self.assertNotIn("temporary_play_permission", game.state.cards[top.object_id].annotations)
        self.replay(game, load=True)

    def test_death_cast_permission_cannot_follow_reexile(self):
        game = self.session(999401)
        source = self.add(game.engine, self.SOURCE)
        top = self.add(game.engine, "Raging Goblin", zone="library", ref="linked-goblin")
        pull = self.add(game.engine, "Pull from Eternity", seat="B", zone="hand")
        crypt = self.add(game.engine, "Tormod's Crypt", seat="B")
        self.add(game.engine, "Generic Bound Plains", seat="B")
        self._death(game, source, red=1)
        incarnation = game.state.cards[top.object_id].logical_object_id
        self.cast(game, "B", pull, [top.ref])
        self.resolve_top(game)
        self.priority(game, "B")
        ability, = game.engine._activated_abilities(game.state.cards[crypt.object_id])
        scenario.accepted_action(self, game.act, "pilot:B", {
            "action_id": f"activate:{crypt.ref}:{ability.ability_id}", "targets": ["A"], "pay": "auto",
        })
        self.resolve_top(game)
        arrived = game.state.cards[top.object_id]
        self.assertEqual("exile", arrived.zone)
        self.assertNotEqual(incarnation, arrived.logical_object_id)
        self.assertNotIn("temporary_play_permission", arrived.annotations)
        self.priority(game, "A")
        self._reject(game, "A", {"action_id": "cast:" + top.ref, "pay": "auto"})
        self.replay(game, load=True)

    def test_mutated_death_filter_is_detected(self):
        with patch("quorune.impulse_access._is_exiled_goblin_creature", return_value=True):
            self.assert_mutation_detected(type(self)("test_death_exiles_ineligible_and_handles_empty_library"),
                                          failures=3)


    def test_next_turn_cast_consumes_the_grant_for_a_changeling(self):
        game = self.session(999501)
        source = self.add(game.engine, self.SOURCE)
        self.add(game.engine, "Generic Bound Plains", ref="generic-cost")
        top = self.add(game.engine, "Universal Automaton", zone="library", ref="all-types")
        self._death(game, source)
        turn = game.state.players["A"].turns_begun
        self.until(game, lambda s: s.state.active_player == "A" and s.state.players["A"].turns_begun == turn + 1
                   and s.state.phase == "precombat_main")
        self.cast(game, "A", game.state.cards[top.object_id])
        self.assertIsNone(self.resolve(game))
        self.assertEqual("battlefield", game.state.cards[top.object_id].zone)
        self.assertNotIn("temporary_play_permission", game.state.cards[top.object_id].annotations)
        self.replay(game, load=True)
