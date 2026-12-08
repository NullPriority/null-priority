from __future__ import annotations

from pathlib import Path
import json
import tempfile
import unittest
from unittest import mock

from common import keep_all, load_assets, make_session
from inherited_composition_fixture import InheritedNativeFixture
from quorune.drawing import DrawPermission
from quorune.engine import CommanderEngine
from quorune.model import StackItem
from quorune.projection import StateProjector
from quorune.record import authoritative_state_hash, checkpoint_envelope, replay_record
from quorune.semantic_choices import (
    SemanticChoiceContext,
    SemanticChoiceContinuation,
    SemanticChoiceError,
    SemanticChoiceFrame,
    SnapshotSemanticChoiceQuery,
)
from quorune.semantic_choices.optional_draw import OptionalDrawHandler
from quorune.semantics import SemanticProgram
from quorune.semantic_runtime import current_draw_permission


def query(*, permission_a: DrawPermission, permission_b: DrawPermission):
    return SnapshotSemanticChoiceQuery(
        seat_order=("A", "B"),
        active_order=("A", "B"),
        libraries_by_seat={"A": (), "B": ()},
        draw_permissions_by_seat={
            "A": permission_a.to_dict(),
            "B": permission_b.to_dict(),
        },
    )


def context(snapshot, *, actor: str = "A") -> SemanticChoiceContext:
    return SemanticChoiceContext(
        actor=actor,
        stack_ref="S1",
        stack_controller="A",
        stack_label="Optional draw witness",
        source_ref="A17",
        card_ref=None,
        semantic_program_id="test:optional-draw",
        semantic_program_version=1,
        query=snapshot,
    )


def continuation(effect) -> SemanticChoiceContinuation:
    return SemanticChoiceContinuation(
        handler_id="choice.draw.optional.v1",
        handler_version=1,
        stack_ref="S1",
        effect=effect,
        remaining=(),
        destination=None,
        note="Optional draw witness",
        semantic_frame=SemanticChoiceFrame(
            semantic_program_id="test:optional-draw",
            semantic_program_version=1,
            stack_object="S1",
            instruction_pointer=0,
            controller="A",
        ),
    )


class OptionalDrawChoiceTests(unittest.TestCase):
    def setUp(self):
        self.handler = OptionalDrawHandler()
        self.unlimited_a = DrawPermission("A", 0)
        self.unlimited_b = DrawPermission("B", 0)

    def test_empty_library_does_not_remove_optional_draw_choice(self):
        snapshot = query(
            permission_a=self.unlimited_a,
            permission_b=self.unlimited_b,
        )
        prepared = self.handler.prepare(
            {"op": "offer_draw", "player": "A", "count": 1},
            context(snapshot),
        )

        self.assertIsNotNone(prepared.request)
        self.assertEqual(
            ("draw", "decline"), prepared.request.choice.legal_values
        )

    def test_max_one_removes_optional_multi_draw_before_task_issue(self):
        limited = DrawPermission("A", 0, 1, ("limit:A",))
        prepared = self.handler.prepare(
            {"op": "offer_draw", "player": "A", "count": 2},
            context(query(permission_a=limited, permission_b=self.unlimited_b)),
        )

        self.assertIsNone(prepared.request)
        self.assertIsNotNone(prepared.auto_continue)

    def test_other_chooser_uses_prospective_drawer_legality(self):
        prohibited_b = DrawPermission("B", 0, 0, ("limit:B",))
        prepared = self.handler.prepare(
            {
                "op": "offer_draw",
                "player": "A",
                "drawer": "B",
                "count": 1,
            },
            context(
                query(
                    permission_a=self.unlimited_a,
                    permission_b=prohibited_b,
                )
            ),
        )

        self.assertIsNone(prepared.request)
        self.assertIsNotNone(prepared.auto_continue)

    def test_acceptance_prepends_canonical_mandatory_draw(self):
        snapshot = query(
            permission_a=self.unlimited_a,
            permission_b=self.unlimited_b,
        )
        effect = {
            "op": "offer_draw",
            "player": "A",
            "drawer": "B",
            "count": 1,
            "private": True,
        }
        completed = self.handler.complete(
            continuation(effect),
            {"choice": "draw"},
            snapshot,
        )

        self.assertEqual(
            {
                "op": "draw",
                "player": "B",
                "count": 1,
                "private": True,
            },
            dict(completed.prepend_effects[0]),
        )

    def test_completion_revalidates_and_rejects_coercion(self):
        prohibited = query(
            permission_a=DrawPermission("A", 0, 0, ("limit:A",)),
            permission_b=self.unlimited_b,
        )
        effect = {
            "op": "offer_draw",
            "player": "A",
            "drawer": "A",
            "count": 1,
            "private": True,
        }
        with self.assertRaisesRegex(SemanticChoiceError, "no longer legally"):
            self.handler.complete(
                continuation(effect), {"choice": "draw"}, prohibited
            )
        with self.assertRaisesRegex(SemanticChoiceError, "positive integer"):
            self.handler.prepare(
                {"op": "offer_draw", "player": "A", "count": True},
                context(
                    query(
                        permission_a=self.unlimited_a,
                        permission_b=self.unlimited_b,
                    )
                ),
            )
        with self.assertRaisesRegex(SemanticChoiceError, "fields are invalid"):
            self.handler.prepare(
                {
                    "op": "offer_draw",
                    "player": "A",
                    "unexpected": True,
                },
                context(
                    query(
                        permission_a=self.unlimited_a,
                        permission_b=self.unlimited_b,
                    )
                ),
            )


class OptionalDrawChoiceIntegrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db, cls.mishra, cls.zimone = load_assets()

    @classmethod
    def tearDownClass(cls):
        cls.db.close()

    def test_optional_draw_choice_is_seat_scoped_and_replays_exactly(self):
        session = make_session(
            self.db,
            self.mishra,
            self.zimone,
            players=2,
            seed=121301,
            auto_pass_empty=False,
        )
        keep_all(session)
        engine = session.engine
        engine.permissions.invalidate_current()
        engine.state.pending_decision = None
        engine.state.priority_player = None
        program = SemanticProgram(
            key="test:optional-draw-replay",
            label="Optional draw replay witness",
            effects=[
                {
                    "op": "offer_draw",
                    "player": "A",
                    "drawer": "A",
                    "count": 1,
                    "private": True,
                }
            ],
            trust_level="provisional",
        )
        engine.semantics.put(program)
        item = StackItem(
            stack_id="optional-draw-replay",
            ref="S-optional-draw-replay",
            kind="triggered_ability",
            controller="A",
            label=program.label,
            semantic_key=program.key,
            visibility=["A", "B"],
        )
        engine.state.stack.append(item)
        engine._begin_resolve_item(
            item,
            program.effects,
            None,
            note="optional draw replay",
        )
        self.assertEqual("semantic.choice", engine.state.pending_decision.kind)
        projector = StateProjector(self.db, engine.state)
        self.assertIsNotNone(projector._decision("pilot:A"))
        self.assertIsNone(projector._decision("pilot:B"))
        session.initial_checkpoint = checkpoint_envelope(engine.state)
        session.commands.clear()
        session.decisions.clear()
        before = len(engine.state.players["A"].zones["hand"])

        result = session.act(
            "pilot:A",
            {
                "action_id": "choose",
                "choice": "draw",
                "reason": "Take the legal optional draw.",
            },
        )

        self.assertTrue(result.ok, result.summary)
        self.assertEqual(
            before + 1,
            len(engine.state.players["A"].zones["hand"]),
        )
        with tempfile.TemporaryDirectory() as temporary:
            record_dir = Path(temporary) / "optional-draw-replay"
            session.save(record_dir)
            replay = replay_record(record_dir, self.db, verify=True)
        self.assertTrue(replay["ok"], replay)

    def test_four_player_chooser_uses_prospective_drawer_legality(self):
        session = make_session(
            self.db,
            self.mishra,
            self.zimone,
            players=4,
            seed=121303,
            auto_pass_empty=False,
        )
        keep_all(session)
        engine = session.engine
        engine.permissions.invalidate_current()
        engine.state.pending_decision = None
        engine.state.priority_player = None
        source = next(
            card
            for card in engine.state.cards.values()
            if card.owner == "B" and card.printed_name == "Island"
        )
        engine.move_card(
            source.object_id,
            "battlefield",
            controller="B",
            log=False,
            semantic_events=False,
        )
        engine.semantics.put(
            SemanticProgram(
                key="test:prospective-drawer-restriction",
                label="Prospective drawer restriction",
                oracle_id=source.oracle_id,
                ability_id="test:prospective-drawer-restriction",
                active_zone="battlefield",
                event="draw.permission",
                handlers=[
                    {
                        "handler_id": "restriction.draw.maximum-per-turn.v1",
                        "schema_version": 1,
                        "event": "draw.permission",
                        "condition": {
                            "affected_player_relation": "source_controller",
                        },
                        "restriction": {"maximum_per_turn": 0},
                    }
                ],
                trust_level="provisional",
            )
        )
        choice = SemanticProgram(
            key="test:other-player-optional-draw",
            label="Other player optional draw",
            effects=[
                {
                    "op": "offer_draw",
                    "player": "A",
                    "drawer": "B",
                    "count": 1,
                    "private": True,
                }
            ],
            trust_level="provisional",
        )
        engine.semantics.put(choice)
        item = StackItem(
            stack_id="other-player-optional-draw",
            ref="S-other-player-optional-draw",
            kind="triggered_ability",
            controller="A",
            label=choice.label,
            semantic_key=choice.key,
            visibility=["A", "B", "C", "D"],
        )
        engine.state.stack.append(item)
        before = len(engine.state.players["B"].zones["hand"])

        with mock.patch.object(
            CommanderEngine,
            "semantic_program_is_current_trusted",
            return_value=True,
        ):
            self.assertIsNone(
                current_draw_permission(engine, "A").maximum_per_turn
            )
            self.assertEqual(
                0,
                current_draw_permission(engine, "B").maximum_per_turn,
            )
            engine._begin_resolve_item(
                item,
                choice.effects,
                None,
                note="prospective drawer legality",
            )

        self.assertIsNone(engine.state.pending_decision)
        self.assertFalse(engine.state.stack)
        self.assertEqual(before, len(engine.state.players["B"].zones["hand"]))



class SelectedDrawLifeNativeTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from common import ROOT
        from quorune.carddb import CardDatabase
        from quorune.deck import DeckDefinition, DeckEntry
        from quorune.rules.capabilities import load_default_capability_registry
        from scripts.build_test_database import build_fixture_database
        from scripts.compact_ci_dependencies import read_card_fixture

        cls.temporary = TemporaryDirectory()
        folder = Path(cls.temporary.name)
        original = ROOT / "tests/fixtures/bound-effect-program-cards.json"
        source = read_card_fixture(original)
        body = next(row for row in source["cards"] if row["name"] == "Generic Bound Body")
        watch = {**body, "oracle_id": "00000000-0000-4000-8000-000000011760", "name": "Causeway Pantry",
                 "type_line": "Artifact", "keywords": [], "power": None, "toughness": None,
                 "oracle_text": "{T}: Each player may draw a card. Each player who drew a card this way gains 3 life."}
        salvage = {**body, "oracle_id": "00000000-0000-4000-8000-000000011761", "name": "Reed Marsh Index",
                   "oracle_text": "Dredge 1", "keywords": ["Dredge"]}
        staged = folder / "selected-draw-life-original.json"
        staged.write_text(json.dumps({**source, "cards": [watch, salvage], "rulings": []}), encoding="utf-8")
        database = folder / "selected-draw-life.sqlite3"
        build_fixture_database([original, staged], database)
        cls.db = CardDatabase(database)
        cls.deck = DeckDefinition("Causeway Pantry test", [DeckEntry("Generic Bound Commander", 1, "commander"),
                                  DeckEntry("Generic Bound Plains", 30)], ["Generic Bound Commander"])
        cls.registry = load_default_capability_registry()

    def start_offer(self, seed):
        game = self.session(seed)
        game.state.config.semantic_policy = "trusted_only"
        source = self.add(game.engine, "Causeway Pantry")
        salvage = self.add(game.engine, "Reed Marsh Index", seat="B", zone="graveyard", ref="reed-index-dredger")
        self.assert_closed(game, source)
        self.prepare(game, actor="A", active="A")
        self.checkpoint(game)
        actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        activation, = (offer for offer in actions if offer["id"].startswith(f"activate:{source.ref}:"))
        result = game.act("pilot:A", {"action_id": activation["id"], "pay": "auto"})
        self.assertTrue(result.ok, result.summary)
        self.assertTrue(game.state.cards[source.object_id].tapped)
        self.resolve(game)
        return game, salvage

    def test_selected_reward_observes_actual_draws_and_replays_through_replacements(self):
        game, salvage = self.start_offer(117601)
        initial_life = {seat: game.state.players[seat].life for seat in "ABCD"}
        before_hands = {seat: set(game.state.players[seat].zones["hand"]) for seat in "ABCD"}
        initial_hand = {seat: len(cards) for seat, cards in before_hands.items()}
        for seat, choice in zip("ABCD", ("draw", "draw", "decline", "draw")):
            self.assertEqual(("semantic.choice", [seat]), (game.state.pending_decision.kind, game.state.pending_decision.actors))
            initial = authoritative_state_hash(game.state)
            foreign = "D" if seat != "D" else "A"
            self.assertFalse(game.act("pilot:" + foreign, {"action_id": "choose", "choice": choice}).ok)
            self.assertEqual(initial, authoritative_state_hash(game.state))
            answer = game.act("pilot:" + seat, {"action_id": "choose", "choice": choice})
            self.assertTrue(answer.ok, answer.summary)
        self.assertEqual("draw.replacement", game.state.pending_decision.kind)
        self.assertEqual(initial_life, {seat: game.state.players[seat].life for seat in "ABCD"})
        card_id, = set(game.state.players["A"].zones["hand"]) - before_hands["A"]
        self.assertNotIn(game.state.cards[card_id].ref, json.dumps(game.packet("pilot:B", full=True)))
        game = self.replay(game, load=True)
        options = game.packet("pilot:B", full=True)["decision"]["ctx"]["options"]
        dredge, = (row["id"] for row in options if "Dredge" in row["label"])
        answer = game.act("pilot:B", {"action_id": "choose", "choice": dredge})
        self.assertTrue(answer.ok, answer.summary)
        self.assertIsNone(self.resolve(game))
        self.assertEqual("hand", game.state.cards[salvage.object_id].zone)
        self.assertEqual(initial_hand["A"] + 1, len(game.state.players["A"].zones["hand"]))
        self.assertEqual(initial_hand["C"], len(game.state.players["C"].zones["hand"]))
        self.assertEqual(initial_hand["D"] + 1, len(game.state.players["D"].zones["hand"]))
        self.assertEqual({"A": initial_life["A"] + 3, "B": initial_life["B"],
                          "C": initial_life["C"], "D": initial_life["D"] + 3},
                         {seat: game.state.players[seat].life for seat in "ABCD"},
                         "Life reward must count actual committed draws and exclude the Dredge replacement")
        self.replay(game, load=True)

    def test_selected_reward_accepted_replacement_mutation_is_killed(self):
        from quorune.native_rules import native

        self.test_selected_reward_observes_actual_draws_and_replays_through_replacements()
        original = native.actual_drawers_in_apnap

        def include_the_accepted_but_replaced_draw(order, drawers):
            self.assertEqual({"A", "D"}, drawers)
            return original(order, {*drawers, "B"})

        with mock.patch.object(native, "actual_drawers_in_apnap", side_effect=include_the_accepted_but_replaced_draw):
            with self.assertRaisesRegex(AssertionError, "Life reward must count actual committed draws"):
                self.test_selected_reward_observes_actual_draws_and_replays_through_replacements()

    def test_selected_reward_zero_drawers_and_raw_effect_denial(self):
        from quorune.errors import GameRuleError
        from quorune.native_rules import native
        from quorune.rules.event_optional_draw_shapes import selected_draw_life_effects
        from quorune.stack_resolution import arbiter_resolution_effects

        game, _ = self.start_offer(117602)
        starting = {seat: (game.state.players[seat].life, len(game.state.players[seat].zones["hand"])) for seat in "ABCD"}
        for seat in "ABCD":
            result = game.act("pilot:" + seat, {"action_id": "choose", "choice": "decline"})
            self.assertTrue(result.ok, result.summary)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(starting, {seat: (game.state.players[seat].life, len(game.state.players[seat].zones["hand"]))
                                     for seat in "ABCD"})
        self.replay(game, load=True)
        for raw in (native.make_selected_draw_life_offer(3), *selected_draw_life_effects(("B",), 3)):
            with self.subTest(raw=raw), self.assertRaises(GameRuleError):
                arbiter_resolution_effects([raw])


if __name__ == "__main__":
    unittest.main()
