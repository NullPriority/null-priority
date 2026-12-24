from __future__ import annotations

import test_fixed_zone_cast_lifecycles as fixture
import json
import unittest
from quorune.record import authoritative_state_hash
from quorune.cast_lifecycles import FIXED_ZONE_CAST_DESIGNATION_FIELD
from quorune.errors import GameRuleError
from quorune.rules.staged_cast_lifecycles import build_staged_cast_offer, commit_staged_cast_lifecycle


class FixedZoneCastLifecycleRuntimeTests(unittest.TestCase):
    _fixture = fixture.FixedZoneCastLifecycleRuntimeTests
    setUpClass = classmethod(_fixture.setUpClass.__func__)
    tearDownClass = classmethod(_fixture.tearDownClass.__func__)
    session = _fixture.session
    add_card = _fixture.add_card
    prepare_main = staticmethod(_fixture.prepare_main)
    action = staticmethod(_fixture.action)

    def _stage_foretell(self, session, seat, ref, *, register=True, name="Foretell Lifecycle Fixture"):
        engine = session.engine
        card = self.add_card(
            session, name=name, ref=ref, seat=seat, register=register,
        )
        engine.state.players[seat].mana_pool.update({"C": 4, "U": 2})
        self.prepare_main(session, seat=seat, active=seat)
        action = self.action(engine, card=card, action="stage_cast_lifecycle")
        result = session.act(f"pilot:{seat}", {"action_id": action["id"], "pay": "auto"})
        self.assertTrue(result.ok, result.summary)
        self.assertEqual(4, sum(engine.state.players[seat].mana_pool.values()))
        self.assertEqual([], engine.state.stack)
        self.assertEqual(seat, engine.state.priority_player)
        self.assertEqual(("exile", True, [seat]), (card.zone, card.face_down, card.known_to))
        self.assertFalse(any(
            row.get("card") == ref and row.get("action") == "cast"
            for row in engine._priority_action_hints(seat)["actions"]
        ))
        return card

    @staticmethod
    def _foretell_reveals(session):
        return [
            event for event in session.engine.state.events
            if event.code == "card.reveal"
            and event.details.get("reason") in {"foretell_owner_left", "foretell_game_end"}
        ]

    def _check_reveal(self, event, owner, reason, cards):
        self.assertEqual(owner, event.actor)
        self.assertEqual(reason, event.details["reason"])
        self.assertEqual([card.object_id for card in cards], event.changed_objects)
        self.assertEqual([
            {"ref": card.ref, "name": card.printed_name, "oracle_id": card.oracle_id}
            for card in cards
        ], event.details["cards"])

    def test_foretell_draw_skips_stale_designations_and_unrelated_face_down_cards(self):
        from quorune.state_based_execution import commit_game_draw

        session = self.session(70214363, players=4)
        engine = session.engine
        second = self._stage_foretell(session, "C", "FT-C")
        first = self._stage_foretell(session, "A", "FT-A", register=False)
        stale = self._stage_foretell(session, "B", "FT-STALE", register=False)
        stale.annotations[FIXED_ZONE_CAST_DESIGNATION_FIELD]["logical_object_id"] = "previous"
        hidden = self.add_card(
            session, name="Plot Lifecycle Fixture", ref="FD-OTHER", seat="A", zone="exile",
        )
        hidden.face_down = True
        hidden.known_to = ["A"]
        hidden.revealed_to = []
        engine.state.cards = dict(reversed(list(engine.state.cards.items())))
        commit_game_draw(engine, reason="Fixture draw")
        self.assertTrue(engine.state.draw)
        a, c = self._foretell_reveals(session)
        self._check_reveal(a, "A", "foretell_game_end", (first,))
        self._check_reveal(c, "C", "foretell_game_end", (second,))
        self.assertEqual("game.draw", engine.state.events[-1].code)
        self.assertNotIn(hidden.object_id, {oid for event in (a, c) for oid in event.changed_objects})
        self.assertNotIn(hidden.printed_name, json.dumps(session.packet("spectator", full=True)))

    def test_foretell_wrong_journal_rejects_before_mana_and_staging(self):
        session = self.session(70214365)
        engine = session.engine
        card = self.add_card(session, name="Foretell Lifecycle Fixture", ref="FT-SAFE")
        engine.state.players["A"].mana_pool.update({"C": 2})
        self.prepare_main(session)
        offer = build_staged_cast_offer(engine, "A", card)
        self.assertIsNotNone(offer)
        command = {**offer.to_dict(), "pay": "auto"}
        before = authoritative_state_hash(engine.state)
        for journal in (
            {"zone.change:3:1:OTHER": ["redirect"]},
            {"zone.change:3:1:FT-SAFE": ["x"], "zone.change:3:2:FT-SAFE": ["y"]},
            {"damage.mana:stale:S:0": ["shield"]},
            {"zone.change:3:1:FT-SAFE": [{"effect_id": "x"}]},
        ):
            with self.subTest(journal=journal), self.assertRaisesRegex(GameRuleError, "replacement"):
                commit_staged_cast_lifecycle(engine, seat="A", response={
                    **command, "_mana_replacement_selections": journal,
                })
            self.assertEqual(before, authoritative_state_hash(engine.state))
        # Successful actions consume the outstanding decision via the session.
        result = session.act("pilot:A", {"action_id": offer.to_dict()["id"], "pay": "auto"})
        self.assertTrue(result.ok, result.summary)
        self.assertEqual("exile", card.zone)
        self.assertEqual(0, engine.state.players["A"].mana_pool.get("C", 0))

    def test_foretell_terminal_reveal_restores_prior_journal_on_rollback(self):
        from quorune.state_based_execution import commit_game_draw

        session = self.session(70214367)
        engine = session.engine
        card = self._stage_foretell(session, "A", "FT-UNDO")
        before = authoritative_state_hash(engine.state)
        with self.assertRaisesRegex(RuntimeError, "terminal fault"):
            with engine.transaction():
                commit_game_draw(engine, reason="Draw before injected failure")
                self.assertEqual(1, len(self._foretell_reveals(session)))
                raise RuntimeError("terminal fault")
        self.assertEqual(before, authoritative_state_hash(engine.state))
        self.assertEqual([], self._foretell_reveals(session))
        self.assertNotIn(card.printed_name, json.dumps(session.packet("pilot:B", full=True)))
        commit_game_draw(engine, reason="Draw after retry")
        event, = self._foretell_reveals(session)
        self._check_reveal(event, "A", "foretell_game_end", (card,))

    def test_foretell_simultaneous_departures_do_not_reveal_survivors_or_repeat_on_draw(self):
        from quorune.state_based_execution import commit_game_draw

        session = self.session(70214370, players=4)
        departing_c = self._stage_foretell(session, "C", "FT-C")
        departing_a = self._stage_foretell(session, "A", "FT-A", register=False)
        survivor = self._stage_foretell(session, "B", "FT-B", register=False)
        engine = session.engine
        before = authoritative_state_hash(engine.state)
        with self.assertRaisesRegex(RuntimeError, "departure fault"):
            with engine.transaction():
                engine._eliminate_players(["A", "C"], reason="Simultaneous fixture loss")
                attempt = self._foretell_reveals(session)
                self.assertEqual(["A", "C"], [event.actor for event in attempt])
                raise RuntimeError("departure fault")
        self.assertEqual(before, authoritative_state_hash(engine.state))
        self.assertFalse(self._foretell_reveals(session))
        self.assertNotIn(survivor.printed_name, json.dumps(session.packet("spectator", full=True)))
        for original in (departing_a, departing_c, survivor):
            restored = engine.state.cards[original.object_id]
            self.assertEqual(("exile", True, [original.owner]),
                             (restored.zone, restored.face_down, restored.known_to))
        survivor = engine.state.cards[survivor.object_id]
        # Reverse the seat input on retry. Owner order must remain stable.
        engine._eliminate_players(["C", "A"], reason="Simultaneous fixture loss")
        first, second = self._foretell_reveals(session)
        self._check_reveal(first, "A", "foretell_owner_left", (departing_a,))
        self._check_reveal(second, "C", "foretell_owner_left", (departing_c,))
        self.assertEqual({"B", "D"}, set(engine.active_seats))
        self.assertFalse(engine.state.game_over)
        self.assertEqual(["B"], survivor.known_to)
        for viewer in ("pilot:D", "spectator"):
            hidden, = session.packet(viewer, full=True)["state"]["players"]["B"]["ex"]
            self.assertEqual({
                "id": survivor.ref, "n": "?", "fd": 1, "foretold": True,
                "foretell_order": survivor.zone_timestamp,
            }, hidden)
        commit_game_draw(engine, reason="Survivors draw")
        previous_a, previous_c, final = self._foretell_reveals(session)
        self.assertEqual((first.event_id, second.event_id), (previous_a.event_id, previous_c.event_id))
        self._check_reveal(final, "B", "foretell_game_end", (survivor,))
        self.assertLess(second.event_id, final.event_id)

