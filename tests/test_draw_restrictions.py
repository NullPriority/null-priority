from __future__ import annotations

from dataclasses import replace
import unittest
from unittest import mock

from common import keep_all, load_assets, make_session

from quorune.drawing import (
    DrawError,
    DrawEventRequest,
    DrawPermission,
    DrawRestriction,
    evaluate_draw_permission,
    prepare_draw_event,
    require_payable_draw_cost,
    validate_prepared_draw,
)
from quorune.engine import CommanderEngine
from quorune.semantics import SemanticProgram
from quorune.semantic_runtime import (
    DRAW_MAXIMUM_HANDLER_ID,
    DrawMaximumHandler,
    DrawRestrictionSourceContext,
    default_draw_restriction_registry,
    current_draw_permission,
)
from quorune.semantic_runtime.context import SemanticNodeError
from native_database_fixture import native_database_teardown


ORDER = ("A", "B", "C", "D")


def descriptor(
    *, relation: str = "opponent", maximum: int = 1
) -> dict[str, object]:
    return {
        "handler_id": DRAW_MAXIMUM_HANDLER_ID,
        "schema_version": 1,
        "event": "draw.permission",
        "condition": {"affected_player_relation": relation},
        "restriction": {"maximum_per_turn": maximum},
    }


class DrawRestrictionModelTests(unittest.TestCase):
    def test_permission_uses_strictest_current_maximum(self):
        permission = evaluate_draw_permission(
            "B",
            drawn_this_turn=1,
            restrictions=(
                DrawRestriction("limit:z", "C17", 1),
                DrawRestriction("limit:a", "A17", 0),
            ),
        )

        self.assertEqual(0, permission.maximum_per_turn)
        self.assertEqual(("limit:a", "limit:z"), permission.restriction_ids)
        self.assertFalse(permission.allows_individual_draw())
        self.assertFalse(permission.allows_complete_draw(1))
        self.assertEqual(permission, DrawPermission.from_dict(permission.to_dict()))

    def test_optional_empty_library_draw_remains_legal_without_a_prohibition(self):
        permission = evaluate_draw_permission(
            "A", drawn_this_turn=0
        )

        self.assertTrue(permission.allows_individual_draw())
        self.assertTrue(permission.allows_complete_draw(1))
        self.assertTrue(permission.allows_complete_draw(7))

    def test_max_one_allows_partial_mandatory_draw_but_not_choice_or_cost(self):
        permission = evaluate_draw_permission(
            "A",
            drawn_this_turn=0,
            restrictions=(DrawRestriction("limit:one", "A21", 1),),
        )

        self.assertTrue(permission.allows_individual_draw())
        self.assertFalse(permission.allows_complete_draw(2))
        with self.assertRaisesRegex(DrawError, "cannot pay a cost"):
            require_payable_draw_cost(permission, 2)

    def test_permission_rejects_coercion_and_noncanonical_ids(self):
        with self.assertRaisesRegex(DrawError, "nonnegative integer"):
            DrawPermission("A", True)
        with self.assertRaisesRegex(DrawError, "unique and canonical"):
            DrawPermission("A", 0, 1, ("z", "a"))
        value = DrawPermission("A", 0).to_dict()
        value["unknown"] = True
        with self.assertRaisesRegex(DrawError, "fields are invalid"):
            DrawPermission.from_dict(value)

    def test_prohibited_draw_is_canonical_and_never_enters_replacement_ordering(self):
        request = DrawEventRequest("draw:prohibited", "A", 0)
        prepared = prepare_draw_event(
            request,
            apnap_order=ORDER,
            prohibition_ids=("limit:A17",),
        )

        self.assertEqual("prohibited", prepared.resolution.kind)
        self.assertFalse(prepared.event.payload["is_draw"])
        self.assertEqual(("limit:A17",), prepared.resolution.prohibition_ids)
        validate_prepared_draw(prepared, apnap_order=ORDER)

        tampered = replace(prepared, prohibition_ids=("limit:B17",))
        with self.assertRaisesRegex(DrawError, "state changed"):
            validate_prepared_draw(tampered, apnap_order=ORDER)

    def test_prohibition_rejects_replacement_state_and_bad_ids(self):
        request = DrawEventRequest("draw:prohibited:bad", "A", 3)
        with self.assertRaisesRegex(DrawError, "unique, and canonical"):
            prepare_draw_event(
                request,
                apnap_order=ORDER,
                prohibition_ids=("z", "a"),
            )
        with self.assertRaisesRegex(DrawError, "cannot enter replacement"):
            prepare_draw_event(
                request,
                apnap_order=ORDER,
                effects=(object(),),
                prohibition_ids=("limit:A",),
            )


class DrawRestrictionComponentTests(unittest.TestCase):
    def context(
        self, player: str, *, controller: str = "A"
    ) -> DrawRestrictionSourceContext:
        return DrawRestrictionSourceContext(
            source_ref="A17",
            source_controller=controller,
            prospective_player=player,
            component_id="program:0",
        )

    def test_opponent_and_controller_relations_lower_exactly(self):
        handler = DrawMaximumHandler()
        self.assertEqual((), handler.lower(descriptor(), self.context("A")))
        restriction = handler.lower(descriptor(), self.context("B"))[0]
        self.assertEqual(1, restriction.maximum_per_turn)
        self.assertIn("A17", restriction.restriction_id)

        controller = handler.lower(
            descriptor(relation="source_controller", maximum=0),
            self.context("A"),
        )[0]
        self.assertEqual(0, controller.maximum_per_turn)

    def test_descriptor_rejects_unknown_and_coerced_values(self):
        handler = DrawMaximumHandler()
        malformed = descriptor()
        malformed["unknown"] = True
        with self.assertRaisesRegex(SemanticNodeError, "unknown"):
            handler.validate(malformed)

        malformed = descriptor(maximum=1)
        malformed["restriction"]["maximum_per_turn"] = True
        with self.assertRaisesRegex(SemanticNodeError, "integer 0 or 1"):
            handler.validate(malformed)

        malformed = descriptor(relation="each")
        with self.assertRaisesRegex(SemanticNodeError, "any, opponent"):
            handler.validate(malformed)

    def test_registry_is_frozen_and_capability_bound(self):
        registry = default_draw_restriction_registry()
        inventory = registry.inventory()
        self.assertEqual(1, len(inventory))
        self.assertEqual(DRAW_MAXIMUM_HANDLER_ID, inventory[0]["handler_id"])
        self.assertEqual(
            ["zone.draw.library_to_hand"],
            inventory[0]["capability_dependencies"],
        )
        with self.assertRaisesRegex(SemanticNodeError, "frozen"):
            registry.register(DrawMaximumHandler())


class DrawRestrictionIntegrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db, cls.mishra, cls.zimone = load_assets()

    tearDownClass = native_database_teardown(temporary_attribute=None)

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
        engine = session.engine
        engine.permissions.invalidate_current()
        engine.state.pending_decision = None
        engine.state.priority_player = None
        return session

    @staticmethod
    def card(engine, seat: str, name: str):
        return next(
            card
            for card in engine.state.cards.values()
            if card.owner == seat and card.printed_name == name
        )

    def stage_restriction(
        self,
        engine,
        *,
        controller: str,
        relation: str,
        maximum: int,
    ):
        source = self.card(engine, controller, "Island")
        engine.move_card(
            source.object_id,
            "battlefield",
            controller=controller,
            log=False,
            semantic_events=False,
        )
        engine.semantics.put(
            SemanticProgram(
                key=f"test:draw-restriction:{source.object_id}",
                label="Draw restriction fixture",
                oracle_id=source.oracle_id,
                ability_id="test:draw-restriction-fixture",
                active_zone="battlefield",
                event="draw.permission",
                handlers=[
                    descriptor(relation=relation, maximum=maximum),
                ],
                trust_level="provisional",
            )
        )
        return source

    def test_stale_dredge_and_draw_choices_reject_before_collection(self):
        from quorune.drawing.coordinator import complete_draw_replacement
        from quorune.record import authoritative_state_hash

        engine = self.session(121205, players=3).engine
        loam = self.card(engine, "B", "Life from the Loam")
        engine.move_card(loam.object_id, "graveyard", log=False, semantic_events=False)
        with mock.patch.object(
            CommanderEngine, "semantic_program_is_current_trusted", return_value=True,
        ):
            engine._begin_draw_sequence("B", 1, reason="pending draw")
            decision = engine.state.pending_decision
            self.assertEqual("draw.replacement", decision.kind)
            self.assertEqual({"B"}, set(decision.payload_by_actor))
            self.assertEqual(
                {"draw", loam.ref},
                {item["id"] for item in decision.payload_by_actor["B"]["options"]},
            )
            self.stage_restriction(engine, controller="A", relation="opponent", maximum=0)
            before = authoritative_state_hash(engine.state)
            with mock.patch(
                "quorune.drawing.coordinator.collect_draw_replacement_effects",
                side_effect=AssertionError("ordinary replacements consulted under lock"),
            ):
                for choice in (loam.ref, "draw", loam.ref):
                    replay = replace(decision, responses={"B": {"choice": choice}})
                    with self.assertRaisesRegex(DrawError, "Draw permission changed"):
                        complete_draw_replacement(engine, replay)
                    self.assertEqual(before, authoritative_state_hash(engine.state))

                    legacy = replace(replay, continuation={
                        "candidates": [{"id": loam.ref, "mill": 3}],
                        "reason": "pending draw", "private": True, "remaining_draws": 1,
                    })
                    with self.assertRaisesRegex(DrawError, "Draw permission changed"):
                        complete_draw_replacement(engine, legacy)
                    self.assertEqual(before, authoritative_state_hash(engine.state))

    def test_draw_lock_precedes_ordinary_prevention(self):
        from quorune.replacement import PreventDraw, ReplacementClass, ReplacementEffect

        engine = self.session(121208, players=3).engine
        prevention = ReplacementEffect(
            effect_id="ordinary-prevention",
            source_id="fixture:prevention",
            event_kind="draw",
            replacement_class=ReplacementClass.OTHER,
            conditions={"is_draw": {"eq": True}},
            operations=(PreventDraw(),),
        )
        library = tuple(engine.state.players["B"].zones["library"])
        with (
            mock.patch.object(
                CommanderEngine, "semantic_program_is_current_trusted", return_value=True,
            ),
            mock.patch(
                "quorune.drawing.coordinator.collect_draw_replacement_effects",
                return_value=(prevention,),
            ) as collect,
        ):
            engine._begin_draw_sequence("B", 1, reason="preventable")
            self.assertEqual("card.draw.prevented", engine.state.events[-1].code)
            collect.assert_called_once_with(engine, "B")
            collect.reset_mock()
            self.stage_restriction(engine, controller="A", relation="opponent", maximum=0)
            engine._begin_draw_sequence("B", 1, reason="prohibited")
            collect.assert_not_called()
        self.assertEqual("card.draw.prohibited", engine.state.events[-1].code)
        self.assertEqual(library, tuple(engine.state.players["B"].zones["library"]))

    def test_lock_between_draws_preserves_first_committed_card(self):
        from quorune.drawing import coordinator

        engine = self.session(121206, players=3).engine
        hand = engine.state.players["B"].zones["hand"]
        initial = tuple(hand)
        snapshots = []
        commit = coordinator.commit_prepared_draw_result

        def commit_then_lock(host, prepared):
            result = commit(host, prepared)
            snapshots.append(tuple(host.state.players["B"].zones["hand"]))
            if len(snapshots) == 1:
                self.stage_restriction(host, controller="A", relation="opponent", maximum=0)
            return result

        with (
            mock.patch.object(
                CommanderEngine, "semantic_program_is_current_trusted", return_value=True,
            ),
            mock.patch.object(coordinator, "commit_prepared_draw_result", commit_then_lock),
            mock.patch.object(
                coordinator, "collect_draw_replacement_effects",
                wraps=coordinator.collect_draw_replacement_effects,
            ) as collect,
        ):
            engine._begin_draw_sequence("B", 2, reason="new restriction")
        collect.assert_called_once_with(engine, "B")
        self.assertEqual(2, len(snapshots))
        self.assertEqual(len(initial) + 1, len(snapshots[0]))
        self.assertEqual(snapshots[0], snapshots[1])
        self.assertEqual("card.draw.prohibited", engine.state.events[-1].code)

    def test_sacrifice_offer_and_payment_share_incarnation_lock(self):
        from quorune.abilities import ActivatedAbility
        from quorune.continuous_effect_model import ContinuousObjectIdentity
        from quorune.continuous_effect_state import commit_continuous_effect
        from quorune.errors import GameRuleError
        from quorune.mana_mode_effects import _apply_sacrifice
        from quorune.record import authoritative_state_hash
        from quorune.rules.activation.availability import _source_cost_availability
        from quorune.sacrifice_prohibition_model import ResolvedSacrificeProhibition

        engine = self.session(121207, players=3).engine
        source = self.card(engine, "A", "Island")
        engine.move_card(source.object_id, "battlefield", controller="A",
                         log=False, semantic_events=False)
        ability = ActivatedAbility(
            ability_id="test-sacrifice", line_index=0, oracle_line="Sacrifice this land: Add {U}.",
            cost_text="Sacrifice this land", effect_text="Add {U}.", zones=("battlefield",),
            mana={}, sacrifice_source=True, mana_ability=True,
        )

        def offer():
            return _source_cost_availability(engine, "A", source, ability)

        def pay():
            _apply_sacrifice(engine, seat="A", source=source, payment_id=None,
                             replacement_selections_by_event=None)

        self.assertIsNone(offer())
        commit_continuous_effect(engine.state, ResolvedSacrificeProhibition(
            effect_id="locked-land", timestamp=engine._next_zone_timestamp(),
            subject=ContinuousObjectIdentity(source.object_id, source.logical_object_id),
        ))
        before = authoritative_state_hash(engine.state)
        for _ in range(2):
            self.assertEqual(("unavailable", "sacrifice_source_prohibited"), offer())
            with self.assertRaisesRegex(GameRuleError, "cannot be sacrificed"):
                pay()
            self.assertEqual(before, authoritative_state_hash(engine.state))
        engine.move_card(source.object_id, "hand", log=False, semantic_events=False)
        engine.move_card(source.object_id, "battlefield", controller="A",
                         log=False, semantic_events=False)
        self.assertIsNone(offer())
        pay()
        self.assertEqual("graveyard", source.zone)

    def test_mandatory_multi_draw_partially_occurs_under_maximum_one(self):
        session = self.session(121201)
        engine = session.engine
        self.stage_restriction(
            engine,
            controller="A",
            relation="source_controller",
            maximum=1,
        )
        before = len(engine.state.players["A"].zones["hand"])

        with mock.patch.object(
            CommanderEngine,
            "semantic_program_is_current_trusted",
            return_value=True,
        ):
            engine._begin_draw_sequence("A", 2, reason="mandatory draw two")

        self.assertEqual(before + 1, len(engine.state.players["A"].zones["hand"]))
        self.assertEqual(
            1,
            engine.state.players["A"].stats["cards_drawn_by_turn"][
                str(engine.state.turn_sequence)
            ],
        )
        self.assertEqual(
            1,
            sum(
                event.code == "card.draw.prohibited"
                for event in engine.state.events
            ),
        )

    def test_draw_prohibition_is_checked_before_dredge_replacements(self):
        session = self.session(121202)
        engine = session.engine
        self.stage_restriction(
            engine,
            controller="A",
            relation="any",
            maximum=0,
        )
        loam = self.card(engine, "B", "Life from the Loam")
        engine.move_card(
            loam.object_id,
            "graveyard",
            log=False,
            semantic_events=False,
        )
        hand_before = len(engine.state.players["B"].zones["hand"])

        with mock.patch.object(
            CommanderEngine,
            "semantic_program_is_current_trusted",
            return_value=True,
        ):
            engine._begin_draw_sequence("B", 1, reason="prohibited draw")

        self.assertIsNone(engine.state.pending_decision)
        self.assertEqual("graveyard", loam.zone)
        self.assertEqual(hand_before, len(engine.state.players["B"].zones["hand"]))
        self.assertEqual("card.draw.prohibited", engine.state.events[-1].code)

    def test_dredge_does_not_consume_maximum_one_draw_allowance(self):
        session = self.session(121203)
        engine = session.engine
        self.stage_restriction(
            engine,
            controller="B",
            relation="source_controller",
            maximum=1,
        )
        loam = self.card(engine, "B", "Life from the Loam")
        engine.move_card(
            loam.object_id,
            "graveyard",
            log=False,
            semantic_events=False,
        )
        library_before = len(engine.state.players["B"].zones["library"])

        with mock.patch.object(
            CommanderEngine,
            "semantic_program_is_current_trusted",
            return_value=True,
        ):
            engine._begin_draw_sequence("B", 2, reason="dredge then draw")
            result = session.act(
                "pilot:B",
                {
                    "action_id": "choose",
                    "choice": loam.ref,
                    "reason": "Replace only the first draw.",
                },
            )

        self.assertTrue(result.ok, result.summary)
        self.assertEqual("hand", loam.zone)
        self.assertEqual(
            library_before - 4,
            len(engine.state.players["B"].zones["library"]),
        )
        self.assertEqual(
            1,
            engine.state.players["B"].stats["cards_drawn_by_turn"][
                str(engine.state.turn_sequence)
            ],
        )
        self.assertFalse(
            any(event.code == "card.draw.prohibited" for event in engine.state.events)
        )

    def test_restriction_rechecks_control_phasing_and_source_zone(self):
        session = self.session(121204)
        engine = session.engine
        source = self.stage_restriction(
            engine,
            controller="A",
            relation="opponent",
            maximum=1,
        )

        with mock.patch.object(
            CommanderEngine,
            "semantic_program_is_current_trusted",
            return_value=True,
        ):
            self.assertIsNone(current_draw_permission(engine, "A").maximum_per_turn)
            self.assertEqual(1, current_draw_permission(engine, "B").maximum_per_turn)
            source.controller = "B"
            self.assertEqual(1, current_draw_permission(engine, "A").maximum_per_turn)
            self.assertIsNone(current_draw_permission(engine, "B").maximum_per_turn)
            source.phased_out = True
            self.assertIsNone(current_draw_permission(engine, "A").maximum_per_turn)
            source.phased_out = False
            engine.move_card(
                source.object_id,
                "graveyard",
                log=False,
                semantic_events=False,
            )
            self.assertIsNone(current_draw_permission(engine, "A").maximum_per_turn)


if __name__ == "__main__":
    unittest.main()
