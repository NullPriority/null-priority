"""Draw availability, empty libraries and follow-up actions use different boundaries."""

from dataclasses import replace
import unittest

from common import load_assets
import test_draw_result_ordering as fixtures
from quorune.drawing import (
    DrawError,
    DrawEventRequest,
    DrawRestriction,
    evaluate_draw_permission,
    prepare_draw_event,
    require_payable_draw_cost,
    validate_prepared_draw,
)
from quorune.replacement import PreventDraw, ReplacementClass, ReplacementEffect
from native_database_fixture import native_database_teardown


class DrawBoundaryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db, cls.mishra, cls.zimone = load_assets()

    tearDownClass = native_database_teardown(temporary_attribute=None)

    session_without_replacements = fixtures.DrawResultCoordinatorTests.session_without_replacements
    install_real_result_doubler = fixtures.DrawResultCoordinatorTests.install_real_result_doubler

    def test_empty_draw_still_replaces_but_prohibition_stops_ordering_and_payment(self):
        order = tuple("BCDA")
        request = DrawEventRequest("draw:empty:614", "B", 0)
        shield = ReplacementEffect(
            effect_id="prevent-empty", source_id="shield", event_kind="draw",
            replacement_class=ReplacementClass.OTHER,
            conditions={"is_draw": {"eq": True}, "library_size": {"eq": 0}},
            operations=(PreventDraw(),),
        )
        ordinary = prepare_draw_event(request, apnap_order=order)
        replaced = prepare_draw_event(request, apnap_order=order, effects=(shield,))
        inapplicable = prepare_draw_event(
            replace(request, library_size=1), apnap_order=order, effects=(shield,),
        )
        self.assertEqual("draw", ordinary.resolution.kind)
        self.assertEqual("prevented", replaced.resolution.kind)
        self.assertEqual(("prevent-empty",), replaced.event.applied_effects)
        self.assertEqual("draw", inapplicable.resolution.kind)
        self.assertEqual((), inapplicable.event.applied_effects)
        limit = DrawRestriction("limit:B", "B17", 1)
        permission = evaluate_draw_permission("B", drawn_this_turn=0, restrictions=(limit,))
        require_payable_draw_cost(permission, 1)
        with self.assertRaises(DrawError):
            require_payable_draw_cost(permission, 2)
        consumed = evaluate_draw_permission("B", drawn_this_turn=1, restrictions=(limit,))
        with self.assertRaises(DrawError):
            require_payable_draw_cost(consumed, 1)
        prohibited = prepare_draw_event(
            request, apnap_order=order, prohibition_ids=consumed.restriction_ids,
        )
        self.assertEqual("prohibited", prohibited.resolution.kind)
        self.assertEqual((), prohibited.event.applied_effects)
        self.assertEqual((), prohibited.journal)
        with self.assertRaisesRegex(DrawError, "cannot enter replacement"):
            prepare_draw_event(
                request, apnap_order=order, effects=(shield,), prohibition_ids=consumed.restriction_ids,
            )
        for prepared in (ordinary, replaced, inapplicable, prohibited):
            validate_prepared_draw(prepared, apnap_order=order)

    def test_doubler_applies_only_while_present_and_finishes_each_draw_first(self):
        engine = self.session_without_replacements().engine
        player = engine.state.players["A"]
        start = engine.state.event_sequence
        original = player.zones["library"][-1]
        engine._begin_draw_sequence("A", 1, reason="before source", private=True)
        self.assertEqual("hand", engine.state.cards[original].zone)
        source = self.install_real_result_doubler(engine)
        before = len(player.zones["hand"])
        top = set(player.zones["library"][-4:])
        engine._begin_draw_sequence("A", 2, reason="during source", private=True)
        self.assertEqual(before + 4, len(player.zones["hand"]))
        self.assertTrue(top.issubset(player.zones["hand"]))
        engine.move_card(source.object_id, "graveyard", log=False, semantic_events=False)
        engine._begin_draw_sequence("A", 1, reason="after source", private=True)
        self.assertEqual(before + 5, len(player.zones["hand"]))
        draw, replaced = "card.draw", "card.draw.replaced.result_draws"
        self.assertEqual(
            [draw, replaced, draw, draw, replaced, draw, draw, draw],
            [event.code for event in engine.state.events
             if event.event_id > start and event.code in (draw, replaced)],
        )

    def test_only_the_original_nonland_draw_inherits_reveal_and_discard(self):
        for doubled in (False, True):
            with self.subTest(doubled=doubled):
                game = self.session_without_replacements(players=4)
                engine = game.engine
                if doubled:
                    self.install_real_result_doubler(engine)
                helper = fixtures.DrawResultCoordinatorTests
                first = helper.put_matching_card_on_top(engine, land=False)
                second = engine.state.players["A"].zones["library"][-2]
                start = engine.state.event_sequence
                engine._begin_draw_sequence(
                    "A", 1, reason="specific card actions", private=True,
                    post_draw_actions=helper.post_draw_actions(),
                )
                self.assertEqual("hand" if doubled else "graveyard", engine.state.cards[first].zone)
                self.assertEqual("hand" if doubled else "library", engine.state.cards[second].zone)
                actions = [event.code for event in engine.state.events if event.event_id > start
                           and event.code in ("card.draw.reveal", "card.draw.discard")]
                self.assertEqual([] if doubled else ["card.draw.reveal", "card.draw.discard"], actions)
                if doubled:
                    for seat in "BCD":
                        view = game.packet("pilot:" + seat, full=True)["state"]["players"]["A"]
                        self.assertNotIn("hand", view)
                        known = {card["id"] for card in view.get("known_hand", [])}
                        self.assertTrue(known.isdisjoint({engine.state.cards[oid].ref for oid in (first, second)}))
