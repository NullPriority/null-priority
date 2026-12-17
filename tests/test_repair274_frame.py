from dataclasses import replace
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

from damage_replacement_support import DamageReplacementPipelineBase
from test_subgame_transfer import _parent, _start, _end, _finish
from quorune.counter_state import CounterChange, commit_counter_changes, plan_counter_changes
from quorune.errors import GameRuleError
from quorune.game_frame import Position
from quorune.life_change import (
    LifeChangeError, LifeChangeRequest, commit_life_change_batch, prepare_life_change_batch,
)
from quorune.model import CardInstance, StackItem
from quorune.rad_counters import RadiationOrigin, collect_rad_trigger, plan_rad_removal
from quorune.rad_counter_model import RAD_EFFECT_FIELD, RAD_TRIGGER_VERSION
from quorune.replacement import MultiplyAmount, ReplacementClass, ReplacementEffect
from quorune.semantic_runtime.life_replacements import from_radiation


def resolving(frame):
    state = frame.opening.state.transaction_snapshot()
    state.stack.append(StackItem("saved", "s", "ability", "B", "Nested",
                                 context={"currently_resolving": True}))
    return Position(state, frame.opening.setup)


class FrameTests(TestCase):
    def test_restart_exile_and_ownership(self):
        position = _parent()
        state = position.state
        seat = state.players["A"]
        seat.zones["battlefield"].remove("A9")
        state.players["D"].zones["battlefield"].append("A9")
        state.cards["A9"].controller = "D"
        state.cards["A9"].phased_out = True
        for uid in ("A-leader", "A8"):
            card = state.cards[uid]
            seat.zones[card.zone].remove(uid)
            card.zone = "exile"
            seat.zones["exile"].append(uid)
        frame = _start(position, restart=True, reserved=("A-leader",))
        child = frame.opening.state
        self.assertEqual(child.players["A"].zones["exile"], ["A-leader"])
        self.assertIn("A-leader", child.commander_oracle_ids["A"])
        self.assertIn("B-leader", child.players["B"].zones["command"])
        self.assertEqual(child.cards["A9"].controller, "A")
        self.assertFalse(child.cards["A9"].phased_out)
        self.assertTrue({"A8", "A9"} <= set(child.players["A"].zones["library"]))
        replay = _start(position, restart=True, reserved=("A-leader",))
        self.assertEqual(child.to_dict(), replay.opening.state.to_dict())
        for invalid in (("A9",), ("A8", "A8"), ("missing",)):
            with self.assertRaises(ValueError):
                _start(position, restart=True, reserved=invalid)

    def test_tail_boundary(self):
        frame = _start(_parent(), restart=True)
        host = SimpleNamespace(state=frame.opening.state)
        seen = []
        frame._finish_restart(host, lambda engine, item, ids: seen.append(
            (item.stack_id, engine.state.started, engine.state.priority_player, ids)))
        self.assertEqual(seen, [("saved", False, None, ())])
        with self.assertRaises(ValueError):
            frame._finish_restart(host, lambda engine, *_: setattr(engine.state, "priority_player", "A"))

    def test_nested_restart_single_resume(self):
        outer = _start(_parent())
        child = outer.push(resolving(outer), stack_id="saved", revision=0, seed=37)
        new = child.restart(resolving(child), stack_id="saved", revision=0, seed=11)
        for stale in (outer, child):
            with self.assertRaises(ValueError):
                _end(stale)
        middle = _end(new)
        self.assertEqual(middle.state.game_id, outer.opening.state.game_id)
        self.assertFalse(middle.state.game_over)
        with self.assertRaises(ValueError):
            _end(new)
        middle.state.game_over, middle.state.winner = True, "B"
        parent = outer.resume(middle, revision=0, finish=_finish, release=lambda _: None)
        self.assertEqual(parent.state.game_id, "parent")
        self.assertFalse(parent.state.game_over)

    def test_import_and_return(self):
        position = _parent()
        frame = _start(position)
        child = frame.opening
        self.assertTrue(frame.outside(child, "A9"))
        self.assertFalse(frame.outside(child, "A0"))
        self.assertTrue(frame.outside(child, "E", player=True))
        self.assertFalse(frame.outside(child, "D", player=True))
        with self.assertRaises(ValueError):
            frame.bring_in(child, position.state.cards["A9"], revision=0,
                           leave=lambda parent, _: setattr(parent, "priority_player", "A"))
        seen = []

        def leave(parent, card):
            self.assertEqual(parent.cards[card.object_id], card)
            seen.append("leave")

        child = frame.bring_in(child, position.state.cards["A9"], revision=0, leave=leave)
        outside = CardInstance("extra", "extra", "extra", "Extra", "A", "A", "outside")
        child = frame.bring_in(child, outside, revision=0)
        self.assertEqual(child.state.cards["extra"].known_to, ["A"])
        self.assertFalse(frame.outside(child, "A9"))
        state = child.state
        state.players["A"].poison = 8
        state.players["A"].zones["command"].remove("A-leader")
        state.players["A"].zones["exile"].append("A-leader")
        state.cards["A-leader"].zone = "exile"
        state.winner, state.game_over = "B", True

        def finish(parent, item, winner):
            with self.assertRaises(ValueError):
                frame.resume(child, revision=0, finish=_finish, release=lambda _: None)
            seen.append("finish")
            _finish(parent, item, winner)

        result = frame.resume(child, revision=0, finish=finish, release=lambda _: seen.append("release"))
        self.assertEqual(seen, ["leave", "finish", "release"])
        self.assertEqual(result.state.players["A"].poison, 5)
        self.assertIn("B-leader", result.state.players["B"].zones["command"])
        self.assertTrue({"A9", "extra", "A-leader"} <= set(result.state.players["A"].zones["library"]))
        self.assertEqual(position.state.cards["A9"].zone, "battlefield")

    def test_suspended_session_blocks_parent(self):
        from contextlib import nullcontext
        from tempfile import TemporaryDirectory
        from quorune.session import CommanderSession

        parent = _parent()
        engine = SimpleNamespace(state=parent.state, transaction=nullcontext)
        session = CommanderSession(None, engine, SimpleNamespace())

        def play(frame):
            self.assertFalse(session.act("pilot:A", {"a": "pass"}).ok)
            with TemporaryDirectory() as folder, self.assertRaises(GameRuleError):
                session.save(folder)
            frame.opening.state.game_over = True
            frame.opening.state.winner = "B"
            return frame.opening

        session._resolve_subgame(parent.setup, stack_id="saved", seed=84, play=play,
                                 finish=_finish, release=lambda _: None)
        self.assertFalse(session._subgame_active)
        self.assertFalse(session.state.stack)
        self.assertIs(session.projector.state, session.state)

    def test_countered_and_foreign(self):
        position = _parent()
        frame = _start(position)
        position.state.stack.clear()
        with self.assertRaises(ValueError):
            _start(position)
        with self.assertRaises(ValueError):
            frame.outside(position, "A8")
        self.assertEqual(frame.opening.state.players["A"].poison, 0)
        self.assertNotIn("mark", frame.opening.state.cards)


class RuntimeTests(DamageReplacementPipelineBase):
    def test_radiation_scope(self):
        host = self.session(729014).engine
        effect = from_radiation(ReplacementEffect(
            effect_id="test-loss", source_id="test", event_kind="life.change",
            replacement_class=ReplacementClass.OTHER, conditions={"direction": {"eq": "loss"}},
            operations=(MultiplyAmount("amount", 2),), label="test",
        ))
        request = LifeChangeRequest("loss", "A", -1, source_controller="A")
        ordinary = prepare_life_change_batch(host, (request,), effects=(effect,))
        self.assertEqual(ordinary.records[0].delta, -1)
        radiation = replace(request, cause="radiation")
        with self.assertRaises(LifeChangeError):
            prepare_life_change_batch(host, (radiation,), effects=(effect,))
        commit_counter_changes(host, plan_counter_changes(host, (CounterChange("player", "A", "rad", 2),)))
        item, = collect_rad_trigger(host, "A", "precombat_main", "main")
        host.state.stack.append(item)
        item.context["currently_resolving"] = True
        raw = {"op": "life", "player": "A", "delta": -1, "cause": "radiation",
               RAD_EFFECT_FIELD: RAD_TRIGGER_VERSION, "_runtime_source": {"stack_ref": item.ref}}
        origin = RadiationOrigin.bind(host, raw, "A")
        plan = plan_rad_removal(host, raw, actor="A")
        batch = prepare_life_change_batch(host, (radiation,), effects=(effect,), radiation_origin=origin)
        before = host.state.players["A"].life
        with self.assertRaises(LifeChangeError):
            commit_life_change_batch(host, batch)
        host.state.stack.pop()
        with self.assertRaises(GameRuleError):
            commit_life_change_batch(host, batch, radiation_counter_plan=plan)
        host.state.stack.append(item)
        commit_life_change_batch(host, batch, radiation_counter_plan=plan)
        self.assertEqual(host.state.players["A"].life, before - 2)
        self.assertEqual(host.state.players["A"].counters["rad"], 1)

    def test_rejected_priority_retry(self):
        session = self.session(734012)
        engine = session.engine
        engine._grant_priority("A")
        engine.pump()
        before = session.state.to_dict()
        token = engine.permissions.capability_for("pilot:A").token

        def fail(_decision):
            engine.state.players["A"].life -= 3
            raise GameRuleError("unpayable")

        with patch.object(engine, "_dispatch_completed_decision", side_effect=fail):
            result = session.act("pilot:A", {"a": "pass"})
        self.assertFalse(result.ok)
        self.assertEqual(session.state.to_dict(), before)
        self.assertEqual(engine.permissions.capability_for("pilot:A").token, token)
        self.assertTrue(session.act("pilot:A", {"a": "pass"}).ok)
