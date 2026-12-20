from __future__ import annotations
from quorune.rules.capabilities import read_capability_registry_document

import json
from dataclasses import replace
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from common import ROOT, advance_fixture_turn, keep_all, make_session, load_fixture_decks
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.cast_lifecycles import (
    FIXED_CAST_LIFECYCLE_CONTEXT_FIELD,
    FIXED_CAST_LIFECYCLE_STACK_ANNOTATION,
    FIXED_ZONE_CAST_DESIGNATION_FIELD,
    FixedCastLifecycleKind,
    REBOUND_CAST_SEMANTIC_KEY,
)
from quorune.errors import GameRuleError
from quorune.model import CardInstance, StackItem
from quorune.oracle_ir import compile_oracle_card, register_generated_programs
from quorune.projection import StateProjector
from quorune.record import (
    authoritative_state_hash,
    checkpoint_envelope,
    replay_record,
)
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry
from quorune.rules.casting.commit import commit_cast
from quorune.rules.casting.model import CastProposalRequest
from quorune.rules.casting.model import CastProposalError
from quorune.rules.casting.proposal import build_cast_proposal
from quorune.session import CommanderSession
from quorune.semantics import SemanticProgram
from quorune.trigger_processing import (
    begin_pending_trigger_batch,
    collect_trigger_items,
    enqueue_trigger_batch,
)
from quorune.rules.staged_cast_lifecycles import (
    build_staged_cast_offer,
    commit_staged_cast_lifecycle,
)
from scripts.build_test_database import build_fixture_database


LIFECYCLE_FIXTURE = ROOT / "tests" / "fixtures" / "fixed-zone-cast-lifecycles.json"


class FixedZoneCastLifecycleCompilerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.temporary = tempfile.TemporaryDirectory()
        database = Path(cls.temporary.name) / "fixed-zone-lifecycle.sqlite3"
        build_fixture_database([LIFECYCLE_FIXTURE], database)
        cls.db = CardDatabase(database)
        cls.capabilities = load_default_capability_registry()

    @classmethod
    def tearDownClass(cls) -> None:
        cls.db.close()
        cls.temporary.cleanup()

    def test_five_fixed_zone_cast_lifecycles_compile_through_shared_owner(self):
        expected = {
            "Foretell Lifecycle Fixture": ("foretell", "{1}{U}", None),
            "Plot Lifecycle Fixture": ("plot", "{2}{R}", None),
            "Escape Lifecycle Fixture": ("escape", "{2}{B}", 2),
            "Rebound Lifecycle Fixture": ("rebound", None, None),
            "Jump-start Lifecycle Fixture": ("jump-start", None, None),
        }
        for name, values in expected.items():
            with self.subTest(name=name):
                compiled = compile_oracle_card(
                    self.db.lookup(name),
                    capability_registry=self.capabilities,
                    capability_profile="commander_review",
                )
                self.assertEqual("exact", compiled.status, compiled.to_dict())
                node = next(
                    node
                    for face in compiled.faces
                    for node in face.nodes
                    if node.event == "cast.cost"
                )
                lifecycle = node.handlers[0]["lifecycle"]
                self.assertEqual(values[0], lifecycle["kind"])
                self.assertEqual(values[1], lifecycle["cost_text"])
                self.assertEqual(values[2], lifecycle.get("exile_count"))
                self.assertIn(
                    "current_ability_fragment_required",
                    node.runtime_coverage,
                )

    def test_jump_start_heading_indexes_child_and_both_zone_obligations(self):
        from quorune.semantic_runtime.cast_lifecycles import FixedCastLifecycleHandler

        handler = FixedCastLifecycleHandler()
        self.assertEqual(
            ("702.133", "702.133a"),
            tuple(rule for rule in handler.rule_references if rule.startswith("702.133")),
        )
        compiled = compile_oracle_card(
            self.db.lookup("Jump-start Lifecycle Fixture"),
            capability_registry=self.capabilities, capability_profile="commander_review",
        )
        node, = (n for face in compiled.faces for n in face.nodes if n.event == "cast.cost")
        self.assertIs(handler.validate(node.handlers[0]).kind, FixedCastLifecycleKind.JUMP_START)
        self.assertTrue({
            "owner_graveyard_cast_permission", "typed_card_discard_additional_cost",
            "mandatory_stack_leave_exile",
        }.issubset(node.runtime_coverage))

    def test_open_zone_cast_forms_remain_residual(self):
        base = self.db.lookup("Escape Lifecycle Fixture")
        cases = (
            ("Escape—{X}{B}, Exile two other cards from your graveyard.", ("Escape",)),
            ("Escape—{2}{B}, Exile any number of other cards from your graveyard.", ("Escape",)),
            ("Foretell {W/U}", ("Foretell",)),
            ("Plot—Sacrifice a creature", ("Plot",)),
            ("Jump-start—Pay 2 life", ("Jump-Start",)),
            ("Rebound {2}", ("Rebound",)),
        )
        for text, keywords in cases:
            with self.subTest(text=text):
                compiled = compile_oracle_card(
                    replace(base, oracle_text=text, keywords=keywords),
                    capability_registry=self.capabilities,
                    capability_profile="commander_review",
                )
                self.assertNotEqual("exact", compiled.status)
                self.assertTrue(compiled.material_residuals)

        for text, keyword in (("Rebound", "Rebound"), ("Jump-start", "Jump-Start")):
            with self.subTest(text=text, type_line="Creature"):
                compiled = compile_oracle_card(
                    replace(
                        base,
                        oracle_text=text,
                        keywords=(keyword,),
                        type_line="Creature — Wizard",
                        power="2",
                        toughness="2",
                    ),
                    capability_registry=self.capabilities,
                    capability_profile="commander_review",
                )
                self.assertNotEqual("exact", compiled.status)
                self.assertTrue(compiled.material_residuals)

    def test_zone_lifecycle_dependency_and_compiler_mutations_fail_closed(self):
        record = self.db.lookup("Foretell Lifecycle Fixture")

        with patch(
            "quorune.compiler.casting_keyword_nodes.fixed_cast_lifecycle_keyword_node",
            return_value=None,
        ):
            compiled = compile_oracle_card(
                record,
                capability_registry=self.capabilities,
                capability_profile="commander_review",
            )
        self.assertNotEqual("exact", compiled.status)

        registry_value = read_capability_registry_document(ROOT / "quorune" / "rules" / "capability-registry.json")
        capability = next(
            value
            for value in registry_value["capabilities"]
            if value["id"] == "casting.lifecycle.fixed_zone_cast"
        )
        capability["status"] = "blocked"
        capability["blockers"] = ["focused mutation"]
        blocked = CapabilityRegistry(registry_value)
        compiled = compile_oracle_card(
            record,
            capability_registry=blocked,
            capability_profile="commander_review",
        )
        self.assertNotEqual("exact", compiled.status)
        self.assertTrue(compiled.material_residuals)


class FixedZoneCastLifecycleRuntimeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.temporary = tempfile.TemporaryDirectory()
        database = Path(cls.temporary.name) / "fixed-zone-lifecycle.sqlite3"
        build_fixture_database(
            [
                ROOT / "tests" / "fixtures" / "scryfall-exact-lists.json",
                LIFECYCLE_FIXTURE,
            ],
            database,
        )
        cls.db = CardDatabase(database)
        cls.mishra, cls.zimone = load_fixture_decks(cls.db)
        cls.capabilities = load_default_capability_registry()
        cls.prepared_rules_by_players = {}

    @classmethod
    def tearDownClass(cls) -> None:
        cls.prepared_rules_by_players.clear()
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
            prepared_rules_by_players=self.prepared_rules_by_players,
        )
        keep_all(session)
        engine = session.engine
        engine.permissions.invalidate_current()
        engine.state.pending_decision = None
        engine.state.priority_player = None
        engine.state.priority_passes = []
        engine.state.stack.clear()
        session.commands.clear()
        session.decisions.clear()
        return session

    def add_card(
        self,
        session,
        *,
        name: str,
        ref: str,
        seat: str = "A",
        zone: str = "hand",
        register: bool = True,
    ) -> CardInstance:
        engine = session.engine
        record = self.db.lookup(name)
        card = CardInstance(
            object_id=f"zone-lifecycle:{ref}",
            ref=ref,
            oracle_id=record.oracle_id,
            printed_name=record.name,
            owner=seat,
            controller=seat,
            zone=zone,
            zone_timestamp=engine.state.timestamp_sequence + 1,
            known_to=(list(engine.seats) if zone != "hand" else [seat]),
            revealed_to=(list(engine.seats) if zone != "hand" else []),
        )
        engine.state.cards[card.object_id] = card
        engine.state.players[seat].zones[zone].append(card.object_id)
        if register:
            register_generated_programs(
                self.db,
                engine.semantics,
                (record,),
                trust_level="provisional",
                capability_registry=self.capabilities,
                capability_profile="commander_review",
                promote_exact_runtime_handlers=True,
                promote_exact_trigger_programs=True,
                promote_exact_effect_programs=True,
                promote_exact_capability_declarations=True,
            )
        return card

    @staticmethod
    def prepare_main(session, *, seat: str = "A", active: str = "A") -> None:
        engine = session.engine
        engine.permissions.invalidate_current()
        engine.state.pending_decision = None
        engine.state.active_player = active
        engine.state.started = True
        engine.state.phase = "precombat_main"
        engine.state.step = "main"
        engine.state.priority_player = seat
        engine.state.priority_passes = []
        engine._grant_priority(seat)
        engine._issue_priority(seat)

    @staticmethod
    def action(engine, *, card: CardInstance, action: str) -> dict:
        return next(
            value
            for value in engine._priority_action_hints(card.owner)["actions"]
            if value.get("card") == card.ref and value.get("action") == action
        )

    @staticmethod
    def resolve_stack(session) -> None:
        for _ in range(20):
            if not session.engine.state.stack:
                return
            principal = session.pending_principals()[0]
            result = session.act(principal, {"action_id": "pass"})
            if not result.ok:
                raise AssertionError(result.summary)
        raise AssertionError("Stack did not resolve")

    def test_foretell_private_staging_persists_without_current_ability_and_replays(self):
        session = self.session(70214301, players=4)
        engine = session.engine
        card = self.add_card(
            session,
            name="Foretell Lifecycle Fixture",
            ref="FORETELL",
        )
        engine.state.players["A"].mana_pool.update({"C": 4, "U": 1})
        self.prepare_main(session)
        stage = self.action(
            engine,
            card=card,
            action="stage_cast_lifecycle",
        )
        result = session.act("pilot:A", {"action_id": stage["id"], "pay": "auto"})
        self.assertTrue(result.ok, result.summary)
        self.assertEqual("exile", card.zone)
        self.assertTrue(card.face_down)
        self.assertEqual(["A"], card.known_to)
        self.assertIn(FIXED_ZONE_CAST_DESIGNATION_FIELD, card.annotations)
        self.assertIn("Foretell Lifecycle Fixture", json.dumps(session.packet("pilot:A", full=True)))
        for principal in ("pilot:B", "pilot:C", "pilot:D", "spectator"):
            self.assertNotIn(
                "Foretell Lifecycle Fixture",
                json.dumps(session.packet(principal, full=True)),
            )

        advance_fixture_turn(engine)
        self.prepare_main(session)
        with patch.object(engine, "_effective_static_component_keys", return_value=()):
            cast = self.action(engine, card=card, action="cast")
        self.assertEqual(
            {"foretell"},
            {option["id"] for option in cast["cost_options"]},
        )
        session.initial_checkpoint = checkpoint_envelope(engine.state)
        session.commands.clear()
        session.decisions.clear()
        result = session.act(
            "pilot:A",
            {"action_id": cast["id"], "cost_option": "foretell", "pay": "auto"},
        )
        self.assertTrue(result.ok, result.summary)
        self.resolve_stack(session)
        self.assertEqual("battlefield", card.zone)
        expected_hash = authoritative_state_hash(engine.state)
        with tempfile.TemporaryDirectory() as temporary:
            game_dir = Path(temporary) / "foretell-replay"
            session.save(game_dir)
            replay = replay_record(game_dir, self.db, verify=True)
        self.assertTrue(replay["ok"], replay)
        self.assertEqual(expected_hash, replay["final_state_hash"])

    def test_plot_uses_both_special_action_and_later_cast_timing(self):
        session = self.session(70217001)
        engine = session.engine
        card = self.add_card(
            session,
            name="Plot Lifecycle Fixture",
            ref="PLOT",
        )
        engine.state.players["A"].mana_pool.update({"C": 2, "R": 1})
        self.prepare_main(session)
        stage = self.action(engine, card=card, action="stage_cast_lifecycle")
        result = session.act("pilot:A", {"action_id": stage["id"], "pay": "auto"})
        self.assertTrue(result.ok, result.summary)
        self.assertFalse(card.face_down)
        self.assertFalse(
            any(
                action.get("card") == card.ref and action.get("action") == "cast"
                for action in engine._priority_action_hints("A")["actions"]
            )
        )
        advance_fixture_turn(engine)
        self.prepare_main(session, active="B")
        self.assertFalse(
            any(action.get("card") == card.ref for action in engine._priority_action_hints("A")["actions"])
        )
        self.prepare_main(session)
        cast = self.action(engine, card=card, action="cast")
        plot = next(option for option in cast["cost_options"] if option["id"] == "plot")
        self.assertEqual(0, sum(plot["requirements"].values()))

    def test_staging_timing_stale_offer_and_payment_fail_without_mutation(self):
        session = self.session(70214302)
        engine = session.engine
        foretell = self.add_card(
            session,
            name="Foretell Lifecycle Fixture",
            ref="FORETELL-ROLLBACK",
        )
        plot = self.add_card(
            session,
            name="Plot Lifecycle Fixture",
            ref="PLOT-TIMING",
        )
        engine.state.players["A"].mana_pool.update({"C": 2, "R": 1})
        self.prepare_main(session, seat="A", active="B")
        self.assertIsNone(build_staged_cast_offer(engine, "A", foretell))
        self.assertIsNone(build_staged_cast_offer(engine, "A", plot))

        self.prepare_main(session)
        offer = build_staged_cast_offer(engine, "A", foretell)
        self.assertIsNotNone(offer)
        assert offer is not None
        before = authoritative_state_hash(engine.state)
        with self.assertRaisesRegex(GameRuleError, "stale"):
            commit_staged_cast_lifecycle(
                engine,
                seat="A",
                response={
                    **offer.to_dict(),
                    "proposal_fingerprint": "0" * 64,
                },
            )
        self.assertEqual(before, authoritative_state_hash(engine.state))

        engine.state.players["A"].mana_pool = {
            symbol: 0 for symbol in "WUBRGC"
        }
        self.assertIsNone(build_staged_cast_offer(engine, "A", foretell))
        engine.state.players["A"].mana_pool.update({"C": 2, "R": 1})
        engine.state.stack.append(
            StackItem(
                stack_id="plot-timing-stack",
                ref="S-PLOT-TIMING",
                kind="triggered_ability",
                controller="A",
                label="Plot timing blocker",
            )
        )
        self.assertIsNone(build_staged_cast_offer(engine, "A", plot))

    def test_escape_pays_fixed_other_card_set_and_revalidates_current_ability(self):
        session = self.session(70213801)
        engine = session.engine
        source = self.add_card(
            session,
            name="Escape Lifecycle Fixture",
            ref="ESCAPE",
            zone="graveyard",
        )
        first = self.add_card(session, name="Sol Ring", ref="ESCAPE-1", zone="graveyard", register=False)
        second = self.add_card(session, name="Sol Ring", ref="ESCAPE-2", zone="graveyard", register=False)
        engine.state.players["A"].mana_pool.update({"C": 2, "B": 1})
        self.prepare_main(session)
        cast = self.action(engine, card=source, action="cast")
        option = next(value for value in cast["cost_options"] if value["id"] == "escape")
        schema = option["choice_schema"]["exile_cards"]
        self.assertEqual(2, schema["count"])
        self.assertEqual({first.ref, second.ref}, set(schema["legal_refs"]))
        request = CastProposalRequest.from_submission(
            "A",
            {
                "card": source.ref,
                "from": "graveyard",
                "cost_option": "escape",
                "exile_cards": [first.ref, second.ref],
                "pay": "auto",
            },
        )
        proposal = build_cast_proposal(engine, request)
        before = authoritative_state_hash(engine.state)
        with patch(
            "quorune.compiled_cast_lifecycles.compiled_fixed_cast_lifecycle_specs",
            return_value=(),
        ):
            with self.assertRaisesRegex(CastProposalError, "contract changed"):
                commit_cast(
                    engine,
                    proposal,
                    request.response(),
                )
        self.assertEqual(before, authoritative_state_hash(engine.state))
        engine.permissions.invalidate_current()
        engine._cast(
            "A",
            {
                "card": source.ref,
                "from": "graveyard",
                "cost_option": "escape",
                "exile_cards": [first.ref, second.ref],
                "pay": "auto",
            },
        )
        self.assertEqual("stack", source.zone)
        self.assertEqual("exile", first.zone)
        self.assertEqual("exile", second.zone)
        self.assertEqual(
            "escape",
            source.annotations[FIXED_CAST_LIFECYCLE_STACK_ANNOTATION]["kind"],
        )

    def test_escape_insufficient_and_duplicate_other_card_payments_fail_closed(self):
        session = self.session(70213802)
        engine = session.engine
        source = self.add_card(
            session,
            name="Escape Lifecycle Fixture",
            ref="ESCAPE-ROLLBACK",
            zone="graveyard",
        )
        first = self.add_card(
            session,
            name="Sol Ring",
            ref="ESCAPE-ONLY",
            zone="graveyard",
            register=False,
        )
        engine.state.players["A"].mana_pool.update({"C": 2, "B": 1})
        self.prepare_main(session)
        self.assertFalse(
            any(
                action.get("card") == source.ref
                for action in engine._priority_action_hints("A")["actions"]
            )
        )
        second = self.add_card(
            session,
            name="Sol Ring",
            ref="ESCAPE-SECOND",
            zone="graveyard",
            register=False,
        )
        before = authoritative_state_hash(engine.state)
        with self.assertRaises(GameRuleError):
            engine._cast(
                "A",
                {
                    "card": source.ref,
                    "from": "graveyard",
                    "cost_option": "escape",
                    "exile_cards": [first.ref, first.ref],
                    "pay": "auto",
                },
            )
        self.assertEqual(before, authoritative_state_hash(engine.state))
        self.assertEqual("graveyard", second.zone)

    def test_jump_start_uses_selected_face_and_own_graveyard(self):
        from quorune.rules.casting.lifecycle_costs import jump_start_result_allowed

        session = self.session(70213305, players=4)
        engine = session.engine
        source = self.add_card(
            session, name="Jump-start Lifecycle Fixture", ref="JUMP-FACES", zone="graveyard",
        )
        record = replace(
            engine.card_record(source), layout="modal_dfc", type_line="Instant // Creature",
            faces=(
                {"name": "First", "type_line": "Instant — Arcane"},
                {"name": "Second", "type_line": "Creature — Wizard"},
            ),
        )
        projection = "quorune.rules.cross_zone_characteristics.prospective_cross_zone_spell_type_line"
        with patch.object(engine, "card_record", return_value=record), patch(projection, return_value=None):
            instant = replace(source, active_face="First")
            creature = replace(source, active_face="Second")
            self.assertTrue(jump_start_result_allowed(engine, "A", instant))
            self.assertFalse(jump_start_result_allowed(engine, "A", creature))
            for opponent in "BCD":
                self.assertFalse(jump_start_result_allowed(engine, opponent, instant))
            self.assertFalse(jump_start_result_allowed(engine, "A", replace(instant, zone="hand")))
        self.assertEqual("graveyard", source.zone)
        self.assertFalse(engine.state.stack)

    def test_jump_start_replaces_hand_destination_only_for_paid_method(self):
        for origin, expected in (("hand", "hand"), ("graveyard", "exile")):
            with self.subTest(origin=origin):
                session = self.session(70213304)
                engine = session.engine
                source = self.add_card(
                    session, name="Jump-start Lifecycle Fixture", ref="JUMP-MOVE", zone=origin,
                )
                discard = self.add_card(
                    session, name="Sol Ring", ref="JUMP-MOVE-COST", register=False,
                )
                engine.state.players["A"].mana_pool.update({"C": 2, "U": 1})
                self.prepare_main(session)
                response = {"card": source.ref, "from": origin, "pay": "auto"}
                if origin == "graveyard":
                    response.update(cost_option="jump-start", discard_cards=[discard.ref])
                engine.permissions.invalidate_current()
                engine._cast("A", response)
                item = engine.state.stack[-1]
                self.assertEqual(origin, discard.zone)
                engine._counter_stack_item(
                    item.ref, destination="hand", reason="fixture", countered_by="B",
                )
                self.assertEqual(expected, source.zone)
                self.assertNotIn(FIXED_CAST_LIFECYCLE_STACK_ANNOTATION, source.annotations)

    def test_jump_start_resulting_spell_rechecked_before_discard(self):
        session = self.session(70213303, players=4)
        engine = session.engine
        source = self.add_card(
            session, name="Jump-start Lifecycle Fixture", ref="JUMP-TYPE", zone="graveyard",
        )
        discard = self.add_card(
            session, name="Sol Ring", ref="JUMP-PRIVATE-COST", register=False,
        )
        engine.state.players["A"].mana_pool.update({"C": 2, "U": 1})
        self.prepare_main(session)
        cast = self.action(engine, card=source, action="cast")
        option = next(value for value in cast["cost_options"] if value["id"] == "jump-start")
        self.assertIn(discard.ref, option["choice_schema"]["discard_cards"]["legal_refs"])
        for principal in ("pilot:B", "pilot:C", "pilot:D", "spectator"):
            self.assertNotIn(discard.ref, json.dumps(session.packet(principal, full=True)))
        from quorune.rules.casting.lifecycle_costs import zone_lifecycle_base_options

        def offered():
            return [value["id"] for value in zone_lifecycle_base_options(
                engine, "A", source, [{"id": "normal"}], cast_without_mana=False,
                force_without_mana_cost=False, suppress_source_costs=False,
            )]

        projection = "quorune.rules.cross_zone_characteristics.prospective_cross_zone_spell_type_line"
        with patch(projection, return_value="Kindred Sorcery — Wizard"):
            self.assertEqual(["jump-start"], offered())
        with patch(projection, return_value="Creature — Wizard"):
            self.assertEqual([], offered())
            engine.permissions.invalidate_current()
            before = authoritative_state_hash(engine.state)
            with self.assertRaises(GameRuleError):
                engine._cast("A", {
                    "card": source.ref, "from": "graveyard", "cost_option": "jump-start",
                    "discard_cards": [discard.ref], "pay": "auto",
                })
            self.assertEqual(before, authoritative_state_hash(engine.state))
            self.assertEqual("hand", discard.zone)
            self.assertEqual("graveyard", source.zone)
            self.assertFalse(engine.state.stack)
        self.assertEqual(["jump-start"], offered())

    def test_jump_start_discards_then_self_exiles_when_countered(self):
        session = self.session(70213301)
        engine = session.engine
        source = self.add_card(
            session,
            name="Jump-start Lifecycle Fixture",
            ref="JUMP",
            zone="graveyard",
        )
        discard = self.add_card(session, name="Sol Ring", ref="JUMP-DISCARD", register=False)
        engine.state.players["A"].mana_pool.update({"C": 2, "U": 1})
        self.prepare_main(session)
        cast = self.action(engine, card=source, action="cast")
        option = next(value for value in cast["cost_options"] if value["id"] == "jump-start")
        self.assertIn(
            discard.ref,
            option["choice_schema"]["discard_cards"]["legal_refs"],
        )
        self.assertNotIn(
            source.ref,
            option["choice_schema"]["discard_cards"]["legal_refs"],
        )
        engine.permissions.invalidate_current()
        engine._cast(
            "A",
            {
                "card": source.ref,
                "from": "graveyard",
                "cost_option": "jump-start",
                "discard_cards": [discard.ref],
                "pay": "auto",
            },
        )
        item = engine.state.stack[-1]
        self.assertEqual("graveyard", discard.zone)
        engine._counter_stack_item(item.ref, reason="fixture", countered_by="B")
        self.assertEqual("exile", source.zone)

    def test_jump_start_resolution_departure_replays_exactly(self):
        session = self.session(70213302, players=4)
        engine = session.engine
        source = self.add_card(
            session,
            name="Jump-start Lifecycle Fixture",
            ref="JUMP-REPLAY",
            zone="graveyard",
        )
        discard = self.add_card(
            session,
            name="Sol Ring",
            ref="JUMP-REPLAY-DISCARD",
            register=False,
        )
        engine.state.players["A"].mana_pool.update({"C": 2, "U": 1})
        self.prepare_main(session)
        cast = self.action(engine, card=source, action="cast")
        session.initial_checkpoint = checkpoint_envelope(engine.state)
        session.commands.clear()
        session.decisions.clear()
        result = session.act(
            "pilot:A",
            {
                "action_id": cast["id"],
                "cost_option": "jump-start",
                "discard_cards": [discard.ref],
                "pay": "auto",
            },
        )
        self.assertTrue(result.ok, result.summary)
        self.resolve_stack(session)
        self.assertEqual("exile", source.zone)
        expected_hash = authoritative_state_hash(engine.state)
        with tempfile.TemporaryDirectory() as temporary:
            game_dir = Path(temporary) / "jump-start-replay"
            session.save(game_dir)
            replay = replay_record(game_dir, self.db, verify=True)
        self.assertTrue(replay["ok"], replay)
        self.assertEqual(expected_hash, replay["final_state_hash"])

    def test_rebound_schedules_identity_pinned_optional_free_cast(self):
        session = self.session(70208801)
        engine = session.engine
        source = self.add_card(
            session,
            name="Rebound Lifecycle Fixture",
            ref="REBOUND",
        )
        engine.state.players["A"].mana_pool.update({"C": 2, "U": 1})
        self.prepare_main(session)
        engine.permissions.invalidate_current()
        engine._cast("A", {"card": source.ref, "cost_option": "normal", "pay": "auto"})
        item = engine.state.stack[-1]
        self.assertEqual(
            "rebound",
            item.context[FIXED_CAST_LIFECYCLE_CONTEXT_FIELD]["kind"],
        )
        engine.state.priority_player = None
        engine._prepare_stack_resolution()
        self.assertEqual("exile", source.zone)
        self.assertEqual(1, len(engine.state.delayed_triggers))

        triggers = collect_trigger_items(
            engine,
            "step.begin",
            {"phase": "beginning", "step": "upkeep", "player": "A"},
        )
        self.assertEqual([REBOUND_CAST_SEMANTIC_KEY], [value.semantic_key for value in triggers])
        enqueue_trigger_batch(engine, triggers)
        self.assertFalse(begin_pending_trigger_batch(engine))
        engine.state.priority_player = None
        engine._prepare_stack_resolution()
        decision = engine.state.pending_decision
        self.assertEqual("selection.exile_cast", decision.kind)
        session.initial_checkpoint = checkpoint_envelope(engine.state)
        session.commands.clear()
        session.decisions.clear()
        result = session.act("pilot:A", {"action": "choose", "choice": "cast"})
        self.assertTrue(result.ok, result.summary)
        self.assertEqual("stack", source.zone)
        rebound_cast = engine.state.stack[-1]
        self.assertNotIn("rebound_from_hand", rebound_cast.context)
        self.resolve_stack(session)
        self.assertEqual("graveyard", source.zone)
        expected_hash = authoritative_state_hash(engine.state)
        with tempfile.TemporaryDirectory() as temporary:
            game_dir = Path(temporary) / "rebound-replay"
            session.save(game_dir)
            replay = replay_record(game_dir, self.db, verify=True)
        self.assertTrue(replay["ok"], replay)
        self.assertEqual(expected_hash, replay["final_state_hash"])

    def test_rebound_competing_exile_choices_checkpoint_and_replay(self):
        for branch in ("rebound", "voidwalker"):
            with self.subTest(branch=branch):
                session = self.session(
                    70208803 if branch == "rebound" else 70208804
                )
                engine = session.engine
                source = self.add_card(
                    session,
                    name="Rebound Lifecycle Fixture",
                    ref=f"REBOUND-COMPETE-{branch.upper()}",
                )
                self.add_card(
                    session,
                    name="Dauthi Voidwalker",
                    ref=f"REBOUND-VOIDWALKER-{branch.upper()}",
                    seat="B",
                    zone="battlefield",
                )
                engine.state.players["A"].mana_pool.update(
                    {"C": 2, "U": 1}
                )
                self.prepare_main(session)
                cast = self.action(engine, card=source, action="cast")
                starting_hand = len(engine.state.players["A"].zones["hand"])
                session.initial_checkpoint = checkpoint_envelope(engine.state)
                session.commands.clear()
                session.decisions.clear()
                result = session.act(
                    "pilot:A",
                    {
                        "action_id": cast["id"],
                        "cost_option": "normal",
                        "pay": "auto",
                    },
                )
                self.assertTrue(result.ok, result.summary)
                for _ in range(4):
                    decision = engine.state.pending_decision
                    if decision is not None and decision.kind == "replacement.order":
                        break
                    principal = session.pending_principals()[0]
                    result = session.act(principal, {"action_id": "pass"})
                    self.assertTrue(result.ok, result.summary)
                decision = engine.state.pending_decision
                self.assertIsNotNone(decision)
                assert decision is not None
                self.assertEqual("replacement.order", decision.kind)
                self.assertEqual(["A"], decision.actors)
                projected = StateProjector(
                    self.db, engine.state
                )._decision("pilot:A")
                self.assertIsNotNone(projected)
                assert projected is not None
                options = projected["ctx"]["options"]
                self.assertEqual(2, len(options))
                selected = next(
                    option["id"]
                    for option in options
                    if (
                        option["id"].startswith("rule:rebound:")
                        if branch == "rebound"
                        else option["id"].startswith(
                            "replacement.zone.destination.v1:"
                        )
                    )
                )
                self.assertEqual("stack", source.zone)
                self.assertFalse(engine.state.delayed_triggers)
                self.assertEqual(
                    starting_hand,
                    len(engine.state.players["A"].zones["hand"]),
                )

                with tempfile.TemporaryDirectory() as temporary:
                    game_dir = Path(temporary) / f"rebound-{branch}-choice"
                    session.save(game_dir)
                    restarted = CommanderSession.load(self.db, game_dir)
                    loaded_source = restarted.engine.state.cards[
                        source.object_id
                    ]
                    loaded_decision = StateProjector(
                        self.db, restarted.engine.state
                    )._decision("pilot:A")
                    self.assertIsNotNone(loaded_decision)
                    assert loaded_decision is not None
                    self.assertIn(
                        selected,
                        {
                            option["id"]
                            for option in loaded_decision["ctx"]["options"]
                        },
                    )
                    hand_before_resume = len(
                        restarted.engine.state.players["A"].zones["hand"]
                    )
                    result = restarted.act(
                        "pilot:A",
                        {"action_id": "choose", "replacement": selected},
                    )
                    self.assertTrue(result.ok, result.summary)
                    self.assertEqual("exile", loaded_source.zone)
                    self.assertFalse(restarted.engine.state.stack)
                    self.assertEqual(
                        hand_before_resume,
                        len(
                            restarted.engine.state.players["A"].zones["hand"]
                        ),
                    )
                    applied = [
                        event.details["effect_id"]
                        for event in restarted.engine.state.events
                        if event.code == "replacement.apply"
                        and event.details.get("object") == loaded_source.ref
                    ]
                    self.assertEqual([selected], applied)
                    if branch == "rebound":
                        self.assertEqual(
                            1, len(restarted.engine.state.delayed_triggers)
                        )
                        self.assertEqual(
                            loaded_source.logical_object_id,
                            restarted.engine.state.delayed_triggers[
                                0
                            ].source_logical_object_id,
                        )
                        self.assertNotIn("void", loaded_source.counters)
                    else:
                        self.assertFalse(
                            restarted.engine.state.delayed_triggers
                        )
                        self.assertEqual(1, loaded_source.counters["void"])
                    expected_hash = authoritative_state_hash(
                        restarted.engine.state
                    )
                    restarted.save(game_dir)
                    replay = replay_record(game_dir, self.db, verify=True)
                self.assertTrue(replay["ok"], replay)
                self.assertEqual(expected_hash, replay["final_state_hash"])

    def test_rebound_competes_with_other_destination_without_scheduling(self):
        session = self.session(70208805)
        engine = session.engine
        source = self.add_card(
            session,
            name="Rebound Lifecycle Fixture",
            ref="REBOUND-COMPETE-HAND",
        )
        replacement_source = self.add_card(
            session,
            name="Sol Ring",
            ref="REBOUND-HAND-SOURCE",
            seat="B",
            zone="battlefield",
            register=False,
        )
        program = SemanticProgram(
            key="test:rebound-hand-replacement",
            label="Put an opponent's graveyard-bound card into its hand",
            oracle_id=replacement_source.oracle_id,
            ability_id="test:rebound-hand-replacement",
            active_zone="battlefield",
            event="zone.change",
            trust_level="provisional",
            handlers=[
                {
                    "handler_id": "replacement.zone.destination.v1",
                    "schema_version": 1,
                    "event": "zone.change",
                    "condition": {
                        "destination": "graveyard",
                        "object_kind": "card",
                        "owner_relation": "opponent",
                    },
                    "destination": "hand",
                    "counters": {},
                }
            ],
        )
        engine.semantics.put(program)
        ordinary_trust = engine.semantic_program_is_current_trusted
        engine.state.players["A"].mana_pool.update({"C": 2, "U": 1})
        self.prepare_main(session)
        engine.permissions.invalidate_current()
        engine._cast(
            "A",
            {"card": source.ref, "cost_option": "normal", "pay": "auto"},
        )

        with patch.object(
            engine,
            "semantic_program_is_current_trusted",
            side_effect=lambda candidate: (
                candidate is program or ordinary_trust(candidate)
            ),
        ):
            engine.state.priority_player = None
            engine._prepare_stack_resolution()
            decision = engine.state.pending_decision
            self.assertIsNotNone(decision)
            assert decision is not None
            self.assertEqual("replacement.order", decision.kind)
            projected = StateProjector(
                self.db, engine.state
            )._decision("pilot:A")
            self.assertIsNotNone(projected)
            assert projected is not None
            options = projected["ctx"]["options"]
            selected = next(
                option["id"]
                for option in options
                if option["id"].startswith(
                    "replacement.zone.destination.v1:"
                )
            )
            result = session.act(
                "pilot:A",
                {"action_id": "choose", "replacement": selected},
            )
        self.assertTrue(result.ok, result.summary)
        self.assertEqual("hand", source.zone)
        self.assertFalse(engine.state.delayed_triggers)

    def test_countered_and_stale_rebound_cards_do_not_receive_a_cast(self):
        session = self.session(70208802)
        engine = session.engine
        countered = self.add_card(
            session,
            name="Rebound Lifecycle Fixture",
            ref="REBOUND-COUNTERED",
        )
        stale = self.add_card(
            session,
            name="Rebound Lifecycle Fixture",
            ref="REBOUND-STALE",
        )
        engine.state.players["A"].mana_pool.update({"C": 4, "U": 2})
        self.prepare_main(session)
        engine.permissions.invalidate_current()
        engine._cast("A", {"card": countered.ref, "pay": "auto"})
        engine._counter_stack_item(
            engine.state.stack[-1].ref,
            reason="counter Rebound",
            countered_by="B",
        )
        self.assertEqual("graveyard", countered.zone)
        self.assertFalse(engine.state.delayed_triggers)

        engine._cast("A", {"card": stale.ref, "pay": "auto"})
        engine.state.priority_player = None
        engine._prepare_stack_resolution()
        self.assertEqual("exile", stale.zone)
        engine.move_card(stale.object_id, "graveyard", reason="stale fixture", log=False)
        engine.move_card(stale.object_id, "exile", reason="new incarnation", log=False)
        triggers = collect_trigger_items(
            engine,
            "step.begin",
            {"phase": "beginning", "step": "upkeep", "player": "A"},
        )
        enqueue_trigger_batch(engine, triggers)
        self.assertFalse(begin_pending_trigger_batch(engine))
        engine.state.priority_player = None
        engine._prepare_stack_resolution()
        self.assertIsNone(engine.state.pending_decision)
        self.assertEqual("exile", stale.zone)

    def test_all_targets_illegal_and_nonhand_rebound_do_not_apply(self):
        targeted_session = self.session(70208806)
        targeted_engine = targeted_session.engine
        targeted = self.add_card(
            targeted_session,
            name="Targeted Rebound Lifecycle Fixture",
            ref="REBOUND-ILLEGAL-TARGET",
        )
        target = self.add_card(
            targeted_session,
            name="Goblin Engineer",
            ref="REBOUND-TARGET",
            seat="B",
            zone="battlefield",
            register=False,
        )
        targeted_engine.state.players["A"].mana_pool.update(
            {"C": 1, "U": 1}
        )
        self.prepare_main(targeted_session)
        targeted_engine.permissions.invalidate_current()
        targeted_engine._cast(
            "A",
            {
                "card": targeted.ref,
                "cost_option": "normal",
                "targets": [target.ref],
                "pay": "auto",
            },
        )
        targeted_engine.move_card(
            target.object_id,
            "hand",
            reason="make every Rebound target illegal",
            log=False,
        )
        targeted_engine.state.priority_player = None
        targeted_engine._prepare_stack_resolution()
        self.assertEqual("graveyard", targeted.zone)
        self.assertFalse(targeted_engine.state.delayed_triggers)
        self.assertTrue(
            any(
                event.code == "target.illegal"
                for event in targeted_engine.state.events
            )
        )

        nonhand_session = self.session(70208807)
        nonhand_engine = nonhand_session.engine
        nonhand = self.add_card(
            nonhand_session,
            name="Rebound Lifecycle Fixture",
            ref="REBOUND-NONHAND",
            zone="graveyard",
        )
        nonhand.annotations["cast_from"] = ["graveyard"]
        nonhand_engine.state.players["A"].mana_pool.update(
            {"C": 2, "U": 1}
        )
        self.prepare_main(nonhand_session)
        nonhand_engine.permissions.invalidate_current()
        nonhand_engine._cast(
            "A",
            {
                "card": nonhand.ref,
                "from": "graveyard",
                "cost_option": "normal",
                "pay": "auto",
            },
        )
        self.assertNotIn(
            FIXED_CAST_LIFECYCLE_STACK_ANNOTATION,
            nonhand.annotations,
        )
        nonhand_engine.state.priority_player = None
        nonhand_engine._prepare_stack_resolution()
        self.assertEqual("graveyard", nonhand.zone)
        self.assertFalse(nonhand_engine.state.delayed_triggers)

    def test_declined_rebound_cast_leaves_the_exiled_incarnation(self):
        session = self.session(70208808)
        engine = session.engine
        source = self.add_card(
            session,
            name="Rebound Lifecycle Fixture",
            ref="REBOUND-DECLINE",
        )
        engine.state.players["A"].mana_pool.update({"C": 2, "U": 1})
        self.prepare_main(session)
        engine.permissions.invalidate_current()
        engine._cast(
            "A",
            {"card": source.ref, "cost_option": "normal", "pay": "auto"},
        )
        engine.state.priority_player = None
        engine._prepare_stack_resolution()
        triggers = collect_trigger_items(
            engine,
            "step.begin",
            {"phase": "beginning", "step": "upkeep", "player": "A"},
        )
        enqueue_trigger_batch(engine, triggers)
        self.assertFalse(begin_pending_trigger_batch(engine))
        engine.state.priority_player = None
        engine._prepare_stack_resolution()
        result = session.act(
            "pilot:A",
            {"action": "choose", "choice": "decline"},
        )
        self.assertTrue(result.ok, result.summary)
        self.assertEqual("exile", source.zone)
        self.assertFalse(engine.state.stack)
        self.assertFalse(
            collect_trigger_items(
                engine,
                "step.begin",
                {"phase": "beginning", "step": "upkeep", "player": "A"},
            )
        )


from inherited_composition_fixture import InheritedNativeFixture


class ControllerPlotCostReductionTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from quorune.deck import DeckDefinition, DeckEntry
        from quorune.rules.capabilities import load_default_capability_registry
        from scripts.build_test_database import build_fixture_database

        cls.temporary = tempfile.TemporaryDirectory()
        folder = Path(cls.temporary.name)
        specs = [
            ("Shale Broker", "Creature — Human Scout", "{2}", 2, [], "2", "4",
             "Plotting cards from your hand costs {1} less.", []),
            ("Uncharted Rampart", "Creature — Ox", "{4}{R}", 5, ["R"], "4", "4", "Plot {2}{R}", ["Plot"]),
            ("Veiled Survey", "Sorcery", "{3}{U}", 4, ["U"], None, None,
             "Draw a card.\nForetell {U}", ["Foretell"]),
        ]
        records = {"schema_version": 1, "fixture_kind": "public_exact-list_card_data",
                   "source": "Original Plot special-action reduction fixtures", "rulings": [],
                   "cards": [
            {"oracle_id": f"00000000-0000-4000-8000-{124100 + index:012d}", "name": name, "mana_cost": mana,
             "cmc": value, "type_line": type_line, "oracle_text": oracle_text, "colors": colors,
             "color_identity": colors, "power": power, "toughness": toughness, "layout": "normal",
             "keywords": keywords, "legalities": {"commander": "legal"}}
            for index, (name, type_line, mana, value, colors, power, toughness, oracle_text, keywords)
            in enumerate(specs)]}
        fixture = folder / "plot-special-price.json"
        fixture.write_text(json.dumps(records), encoding="utf-8")
        db_path = folder / "plot-special-price.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures/bound-effect-program-cards.json", fixture], db_path)
        cls.db = CardDatabase(db_path)
        cls.registry = load_default_capability_registry()
        commander = "Generic Bound Commander"
        cls.deck = DeckDefinition("Original Plot price", [
            DeckEntry(commander, 1, "commander"), DeckEntry("Generic Bound Plains", 30),
        ], [commander])

    def _quote(self, *, copies, only_colorless=False):
        from quorune.rules.staged_cast_lifecycles import build_staged_cast_offer

        game = self.session(124100 + copies)
        game.state.config.semantic_policy = "trusted_only"
        for index in range(copies):
            provider = self.add(game.engine, "Shale Broker", ref=f"own-plot-provider-{index}")
            self.assert_closed(game, provider)
        other = self.add(game.engine, "Shale Broker", seat="B", ref="opposing-plot-provider")
        self.assert_closed(game, other)
        plot = self.add(game.engine, "Uncharted Rampart", zone="hand")
        foretell = self.add(game.engine, "Veiled Survey", zone="hand")
        self.assert_closed(game, plot)
        self.assert_closed(game, foretell)
        mana = {"C": 5, "R": 0 if only_colorless else 1}
        self.prepare(game, mana=mana)
        self.checkpoint(game)
        if only_colorless:
            self.assertIsNone(build_staged_cast_offer(game.engine, "A", plot))
            return
        plot_offer = build_staged_cast_offer(game.engine, "A", plot).to_dict()
        foretell_offer = build_staged_cast_offer(game.engine, "A", foretell).to_dict()
        normal = self.action(game, "A", plot)
        base_option, = [option for option in normal["cost_options"] if option["id"] == "normal"]
        self.assertEqual(4, base_option["requirements"]["GENERIC"])
        self.assertEqual(2 - copies, plot_offer["requirements"]["GENERIC"])
        self.assertEqual(1, plot_offer["requirements"]["R"])
        self.assertEqual(2, foretell_offer["requirements"]["GENERIC"])
        result = game.act("pilot:A", {"action_id": plot_offer["id"], "pay": "auto"})
        self.assertTrue(result.ok, result.summary)
        current = game.state.cards[plot.object_id]
        self.assertEqual(("exile", False), (current.zone, current.face_down))
        self.assertEqual(3 + copies, game.state.players["A"].mana_pool["C"])
        self.assertEqual(0, game.state.players["A"].mana_pool.get("R", 0))
        self.assertFalse(any(row.card_object_id == current.object_id for row in game.state.stack))
        self.replay(game, load=True)

    def test_own_active_plot_reducers_stack_only_on_generic_special_action_price(self):
        for copies in (0, 1, 2):
            with self.subTest(copies=copies):
                self._quote(copies=copies)
        self._quote(copies=2, only_colorless=True)

    def test_native_plot_price_mutation_does_not_survive_normal_offer_and_commit_witness(self):
        from quorune.card_programs.binding import bind_semantic_program_runtime
        from quorune.rules.plot_cost_reduction import CAPABILITY, native

        self._quote(copies=1)
        game = self.session(124111)
        provider = self.add(game.engine, "Shale Broker")
        self.assert_closed(game, provider)
        program, = game.engine.semantics.programs_for_oracle(provider.oracle_id)
        retained = tuple(c for c in program.capability_dependencies if c != CAPABILITY)
        omitted = replace(program, capability_dependencies=retained,
            capability_closure=self.registry.closure(retained, profile="commander_review").to_dict() if retained else None)
        self.assertFalse(bind_semantic_program_runtime(
            omitted, capability_registry=self.registry, profile="commander_review")["strict"])
        with patch.object(native, "reduce_plot_generic_requirement", side_effect=lambda requirement, grants: requirement):
            with self.assertRaises(AssertionError):
                self._quote(copies=1)

if __name__ == "__main__":
    unittest.main()


LOCKED_DRAW_NAME = "Gauge the Tide"
LOCKED_DRAW_BODY = (
    "Draw X cards, where X is the greatest power among creatures you controlled as you cast this spell. "
    "If this spell was cast from exile, you gain 3 times X life."
)


class CastLockedNativeTests(InheritedNativeFixture, unittest.TestCase):
    TALL = "Hilltop Surveyor"
    SHORT = "Lowland Surveyor"
    FUEL = "Departing Beacon"
    REMOVE = "Erase the Marker"
    CAST_COPY = "Recover an Impression"
    STACK_COPY = "Echo the Gauge"
    RESERVE = "Gauge Reserve"

    @classmethod
    def setUpClass(cls):
        from quorune.deck import DeckDefinition, DeckEntry

        cls.temporary = tempfile.TemporaryDirectory()
        directory = Path(cls.temporary.name)
        base = json.loads((ROOT / "tests/fixtures/bound-effect-program-cards.json").read_bytes())

        def row(number, name, type_line, cost, cmc, colors, rules, power=None, keywords=()):
            return {**base["cards"][0], "oracle_id": f"00000000-0000-4000-8000-{number:012d}",
                    "name": name, "type_line": type_line, "mana_cost": cost, "cmc": cmc,
                    "oracle_text": rules, "power": None if power is None else str(power),
                    "toughness": None if power is None else "4", "colors": list(colors),
                    "color_identity": list(colors), "keywords": list(keywords)}

        additions = [
            row(99201, LOCKED_DRAW_NAME, "Instant", "{2}{U}", 3, "U", LOCKED_DRAW_BODY + "\nForetell {U}", keywords=("Foretell",)),
            row(99202, cls.TALL, "Creature — Scout", "{W}", 1, "W", "", 4),
            row(99203, cls.SHORT, "Creature — Scout", "{W}", 1, "W", "", 3),
            row(99204, cls.FUEL, "Creature — Scout", "{W}", 1, "W", "{T}, Sacrifice this creature: Add one mana of any type.", 6),
            row(99205, cls.REMOVE, "Instant", "{W}", 1, "W", "Destroy target creature."),
            row(99206, cls.CAST_COPY, "Sorcery", "{U}", 1, "U", "Exile target instant or sorcery card from a graveyard. "
                "Copy that card. You may cast the copy without paying its mana cost."),
            row(99207, cls.STACK_COPY, "Instant", "{U}", 1, "U",
                "Copy target instant or sorcery spell. You may choose new targets for the copy."),
            {**row(99208, cls.RESERVE, "Land", "", 0, "", "{T}: Add {U}."), "color_identity": ["U"]},
        ]
        fixture = directory / "cast-locked-gauge.json"
        fixture.write_text(json.dumps({**base, "cards": [*base["cards"][:2], *additions], "rulings": []}), encoding="utf-8")
        database = directory / "cast-locked-gauge.sqlite3"
        build_fixture_database([fixture], database)
        cls.db = CardDatabase(database)
        cls.registry = load_default_capability_registry()
        commander = "Generic Bound Commander"
        cls.deck = DeckDefinition("Original cast-locked maximum", [DeckEntry(commander, 1, "commander"),
                                   DeckEntry("Generic Bound Plains", 30)], [commander])

    def test_capture_samples_after_sacrificial_mana_payment(self):
        from quorune.cast_event_amounts import CAST_LOCKED_AMOUNT_FIELD

        game = self.session(9332961)
        spell = self.add(game.engine, LOCKED_DRAW_NAME, zone="hand")
        fuel = self.add(game.engine, self.FUEL)
        witness = self.add(game.engine, self.SHORT)
        fuel.acquired_control_turn_count = -1
        self.prepare(game, mana={"C": 2})
        for card in (spell, fuel):
            self.assert_closed(game, card)
        self.checkpoint(game)
        self.assertEqual(6, game.engine._numeric_stat(fuel.object_id, "power"))
        self.cast(game, "A", spell)
        self.assertEqual("graveyard", game.state.cards[fuel.object_id].zone)
        receipt = game.state.stack[-1].context[CAST_LOCKED_AMOUNT_FIELD]
        self.assertEqual((3, "hand"), (receipt["amount"], receipt["origin"]))
        self.assertEqual(3, game.engine._numeric_stat(witness.object_id, "power"))
        hand = len(game.state.players["A"].zones["hand"])
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(hand + 3, len(game.state.players["A"].zones["hand"]))
        self.assertEqual(40, game.state.players["A"].life)
        self.replay(game, load=True)

    def test_stack_copy_keeps_locked_amount_but_only_original_actual_exile_cast_gains_life(self):
        from quorune.cast_event_amounts import CAST_LOCKED_AMOUNT_FIELD, CAST_LOCKED_COPY_FIELD

        game = self.session(9332962)
        spell = self.add(game.engine, LOCKED_DRAW_NAME, zone="hand")
        tall = self.add(game.engine, self.TALL)
        self.add(game.engine, self.SHORT)
        remove = self.add(game.engine, self.REMOVE, seat="B", zone="hand")
        copy_spell = self.add(game.engine, self.STACK_COPY, seat="B", zone="hand")
        self.add(game.engine, "Generic Bound Plains", seat="B", ref="gauge-copy-white-source")
        self.add(game.engine, self.RESERVE, seat="B", ref="gauge-copy-blue-source")
        self.prepare(game, mana={"C": 2, "U": 1})
        for card in (spell, remove, copy_spell):
            self.assert_closed(game, card)
        self.checkpoint(game)
        actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        stage, = (row for row in actions if row.get("action") == "stage_cast_lifecycle" and row.get("card") == spell.ref)
        accepted = game.act("pilot:A", {"action_id": stage["id"], "pay": "auto"})
        self.assertTrue(accepted.ok, accepted.summary)
        game = self.replay(game, load=True)
        advance_fixture_turn(game.engine)
        self.prepare(game, mana={"U": 1})
        self.checkpoint(game)
        accepted = game.act("pilot:A", {"action_id": "cast:" + spell.ref, "cost_option": "foretell", "pay": "auto"})
        self.assertTrue(accepted.ok, accepted.summary)
        original = game.state.stack[-1]
        self.assertEqual(4, original.context[CAST_LOCKED_AMOUNT_FIELD]["amount"])
        self.cast(game, "B", remove, [tall.ref])
        self.resolve_top(game)
        self.assertEqual("graveyard", game.state.cards[tall.object_id].zone)
        self.cast(game, "B", copy_spell, [original.ref])
        self.resolve_top(game)
        current = game.state.stack[-1]
        self.assertEqual("spell_copy", current.kind)
        self.assertEqual(original.ref, current.context[CAST_LOCKED_COPY_FIELD])
        self.assertEqual(original.context[CAST_LOCKED_AMOUNT_FIELD], current.context[CAST_LOCKED_AMOUNT_FIELD])
        hand = {seat: len(game.state.players[seat].zones["hand"]) for seat in "AB"}
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        self.assertEqual({seat: amount + 4 for seat, amount in hand.items()},
                         {seat: len(game.state.players[seat].zones["hand"]) for seat in "AB"})
        self.assertEqual((52, 40), tuple(game.state.players[seat].life for seat in "AB"))
        self.replay(game, load=True)

    def test_a_fresh_cast_of_a_card_copy_captures_its_own_exile_cast_facts(self):
        from quorune.cast_event_amounts import CAST_LOCKED_AMOUNT_FIELD, CAST_LOCKED_COPY_FIELD

        game = self.session(9332963)
        original = self.add(game.engine, LOCKED_DRAW_NAME, zone="graveyard")
        copy_maker = self.add(game.engine, self.CAST_COPY, zone="hand")
        self.add(game.engine, self.SHORT)
        self.prepare(game, mana={"U": 1})
        for card in (original, copy_maker):
            self.assert_closed(game, card)
        self.checkpoint(game)
        self.cast(game, "A", copy_maker, [original.ref])
        self.assertEqual("semantic.choice", self.resolve(game).kind)
        context = game.packet("pilot:A", full=True)["decision"]["ctx"]
        option, = context["cast_options"]
        accepted = game.act("pilot:A", {"action_id": "choose", "choice": "cast",
                                         "cast": {"cost_option": option["id"], "targets": []}})
        self.assertTrue(accepted.ok, accepted.summary)
        item = next(item for item in game.state.stack if CAST_LOCKED_AMOUNT_FIELD in item.context)
        card = game.state.cards[item.card_object_id]
        self.assertEqual("spell", item.kind)
        self.assertTrue(card.is_card_copy)
        self.assertNotEqual(original.object_id, card.object_id)
        self.assertNotIn(CAST_LOCKED_COPY_FIELD, item.context)
        fact = item.context[CAST_LOCKED_AMOUNT_FIELD]
        self.assertEqual((item.ref, card.logical_object_id, 3, "exile"),
                         tuple(fact[key] for key in ("original_stack", "original_object", "amount", "origin")))
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(49, game.state.players["A"].life)
        self.replay(game, load=True)

    def test_missing_cast_receipt_and_missing_copy_root_fail_closed(self):
        from types import SimpleNamespace

        from _quorune_rules_native import bind_cast_locked_amount_native, cast_locked_copy_fields_native
        from quorune.cast_event_amounts import CAST_LOCKED_COPY_FIELD

        with self.assertRaisesRegex(ValueError, "complete committed facts"):
            bind_cast_locked_amount_native(SimpleNamespace(context={}), None, (), {"op": "draw"})
        with self.assertRaisesRegex(ValueError, "original receipt"):
            cast_locked_copy_fields_native({CAST_LOCKED_COPY_FIELD: "S1"})


class OwnTurnGraveyardDepartureDrawTests(InheritedNativeFixture, unittest.TestCase):
    OBSERVER = 'Marsh Ledger Keeper'
    FLASHBACK = 'Second Passage'
    SWEEP = 'Clean the Silt Basin'
    TEXT = ('Whenever one or more cards leave your graveyard during your turn, draw a card. '
            'This ability triggers only once each turn.')

    @classmethod
    def setUpClass(cls):
        from quorune.deck import DeckDefinition, DeckEntry

        cls.temporary = tempfile.TemporaryDirectory()
        directory = Path(cls.temporary.name)
        base = json.loads((ROOT / 'tests/fixtures/bound-effect-program-cards.json').read_bytes())

        def row(index, name, kind, text, **extra):
            return {**base['cards'][0], 'oracle_id': f'00000000-0000-4000-8000-{994291 + index:012d}',
                    'name': name, 'type_line': kind, 'oracle_text': text, 'mana_cost': '{W}', 'cmc': 1,
                    'colors': ['W'], 'color_identity': ['W'], 'power': None, 'toughness': None, 'keywords': [], **extra}

        cards = [row(0, cls.OBSERVER, 'Enchantment', cls.TEXT),
                 row(1, cls.FLASHBACK, 'Instant', 'You gain 1 life.\nFlashback {W}', keywords=['Flashback']),
                 row(2, cls.SWEEP, 'Instant', "Exile target player's graveyard.")]
        fixture = directory / 'original-graveyard-departure.json'
        fixture.write_text(json.dumps({**base, 'cards': [*base['cards'][:2], *cards], 'rulings': []}), encoding='utf-8')
        path = directory / 'original-graveyard-departure.sqlite3'
        build_fixture_database([fixture], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        commander = 'Generic Bound Commander'
        cls.deck = DeckDefinition('Original grouped own-turn graveyard draw',
                                  [DeckEntry(commander, 1, 'commander'), DeckEntry('Generic Bound Plains', 30)], [commander])

    def _compile_closed_scope(self):
        from quorune.rules import grouped_graveyard_departure as model
        from quorune.rules.event_subscriptions import GRAVEYARD_DEPARTURE_LOOKBACK_EVENT

        row = self.db.lookup(self.OBSERVER, fuzzy=False)
        options = {'capability_registry': self.registry, 'capability_profile':'commander_review'}
        ir = compile_oracle_card(row, **options)
        self.assertEqual('exact', ir.status, ir.material_residuals)
        node, = ir.faces[0].nodes
        self.assertIn(model.DEPARTURE_DRAW_COVERAGE, node.runtime_coverage)
        self.assertEqual(GRAVEYARD_DEPARTURE_LOOKBACK_EVENT, node.event)
        self.assertEqual({'schema_version':1,'kind':'once_per_turn'}, node.trigger_limit)
        for text in (self.TEXT.replace('your graveyard', "an opponent's graveyard"),
                     self.TEXT.replace(' during your turn', ''), self.TEXT.replace('draw a card', 'draw two cards')):
            with self.subTest(text=text):
                other = compile_oracle_card(replace(row, oracle_text=text), **options)
                self.assertFalse(any(model.DEPARTURE_DRAW_COVERAGE in n.runtime_coverage
                                     for face in other.faces for n in face.nodes))

    def test_compiler_keeps_the_once_use_exactly_on_own_turn_and_own_zone(self):
        self._compile_closed_scope()

    def test_mutating_the_closed_departure_lowering_is_killed(self):
        from unittest.mock import patch

        with patch('_quorune_rules_native.native_own_turn_graveyard_departure_draw', return_value=None):
            with self.assertRaises(AssertionError):
                self._compile_closed_scope()

    def _cast_flashback(self, game, card):
        self.priority(game, 'A')
        offered = self.action(game, 'A', card)
        option, = [choice for choice in offered['cost_options'] if choice['id'].startswith('flashback')]
        result = game.act('pilot:A', {'action_id':offered['id'], 'cost_option':option['id'], 'pay':'auto'})
        self.assertTrue(result.ok, result.summary)
        self.assertEqual('stack', game.state.cards[card.object_id].zone)

    def _departure_case(self, *, cast_first):
        game = self.session(934291 + int(cast_first))
        observer = self.add(game.engine, self.OBSERVER, ref='graveyard-draw-owner')
        foreign = self.add(game.engine, self.OBSERVER, seat='B', ref='graveyard-draw-other-turn')
        flashback = self.add(game.engine, self.FLASHBACK, zone='graveyard', ref='committed-noncreature-departure')
        sweeps = [self.add(game.engine, self.SWEEP, zone='hand', ref=f'graveyard-sweep-{i}') for i in range(2)]
        for i in range(3):
            self.add(game.engine, 'Generic Bound Plains', zone='graveyard', ref=f'own-gY-{i}')
        self.add(game.engine, 'Generic Bound Plains', seat='B', zone='graveyard', ref='foreign-gY')
        for card in (observer, foreign, flashback, *sweeps):
            self.assert_closed(game, card)
        self.prepare(game, mana={'W': 5})
        self.checkpoint(game)
        self.cast(game, 'A', sweeps[0], ['B'])
        self.assertIsNone(self.resolve(game))
        self.assertEqual(0, self.trigger_count(game, observer))
        self.assertEqual(0, self.trigger_count(game, foreign))
        if cast_first:
            previous = len(game.state.players['A'].zones['hand'])
            self._cast_flashback(game, flashback)
            self.assertEqual(1, self.trigger_count(game, observer))
            self.assertEqual('cast', game.state.stack[-1].context.get('cause'))
            game = self.replay(game, load=True)
            self.resolve_top(game)
            self.assertEqual('stack', game.state.cards[flashback.object_id].zone)
            self.assertEqual(previous + 1, len(game.state.players['A'].zones['hand']))
            self.assertIsNone(self.resolve(game))
        self.cast(game, 'A', sweeps[1], ['A'])
        hand = len(game.state.players['A'].zones['hand'])
        self.assertIsNone(self.resolve(game))
        self.assertEqual(hand + (0 if cast_first else 1), len(game.state.players['A'].zones['hand']),
                         'a grouped move uses one draw and does not refresh a spent trigger')
        self.assertEqual(0, self.trigger_count(game, foreign))
        self.replay(game, load=True)

    def test_actual_nonsingular_departure_or_cast_uses_one_private_draw_in_the_turn(self):
        for cast_first in (False, True):
            with self.subTest(cast_first=cast_first):
                self._departure_case(cast_first=cast_first)
