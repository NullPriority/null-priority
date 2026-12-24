import unittest
from types import SimpleNamespace as Row

from tests import test_impl247_27
from quorune.errors import GameRuleError
from quorune.record import authoritative_state_hash
from quorune.semantic_choices.clash import resolve_clash
from quorune.semantic_choices.connive import subject_groups, _discard_snapshot
from quorune.semantic_choices.model import SemanticChoiceError


class LibraryTests(unittest.TestCase):
    def setUp(self):
        fixture = test_impl247_27.LibraryInstructionTests()
        fixture.setUpClass()
        self.addCleanup(fixture.doClassCleanups)
        fixture.setUp()
        self.fx = fixture
        self.host = fixture.host

    def test_repair285_library_LibraryTests_partition(self):
        for text, kwargs in (("Each player scries 2.", {}),
                             ("Fateseal 2.", {"resolved_opponent": "D"})):
            current = self.fx.begin(text, **kwargs)
            saved = current.private_checkpoint(self.host)
            saved["windows"][0][-1][0] = "changed"
            with self.assertRaises(SemanticChoiceError):
                self.fx.begin(text, checkpoint=saved)
            before = authoritative_state_hash(self.host.state)

            def corrupt(seat, cards):
                self.host.state.players["A"].life += 1

            def choose(seat, payload):
                return self.fx.split(self.fx.top("D" if kwargs else seat))

            with self.assertRaises(SemanticChoiceError):
                current.resolve(self.host, show=corrupt, decide=choose)
            self.assertEqual(before, authoritative_state_hash(self.host.state))
            current.resolve(self.host, show=lambda *_: None, decide=choose)
            self.assertIsNone(current.pending)

    def test_repair285_library_LibraryTests_clash(self):
        before = authoritative_state_hash(self.host.state)

        def play(stage):
            def answer(kind, value):
                if stage == kind:
                    self.host.state.players["A"].life += 1
                return value
            return resolve_clash(self.host, "Clash with an opponent.", "B",
                                 choose_opponent=lambda *_: answer("opponent", "D"),
                                 choose_bottom=lambda _: answer("placement", True))

        for stage in ("opponent", "placement"):
            with self.assertRaises(GameRuleError):
                play(stage)
            self.assertEqual(before, authoritative_state_hash(self.host.state))
        result = play(None)
        self.assertEqual(set(result.participants), {"B", "D"})
        self.assertEqual(result.winner, type(result).restore(result.record()).winner)

    def test_private_callback_rollback(self):
        from quorune.model import Capability
        from quorune.util import stable_json_bytes
        from hashlib import sha256

        def snapshot():
            return sha256(stable_json_bytes(self.host.state.to_dict())).digest()

        def mutate():
            if kind == "event":
                self.host._log("A", "test", "Unexpected event")
            elif kind == "capability":
                self.host.state.capabilities["test"] = Capability(
                    "test", "decision", "A", "player", "A", [], 0,
                )
            else:
                self.host.main_action_setup = object()

        for kind in ("event", "capability", "setup"):
            for stage in ("show", "decide", "opponent", "placement"):
                with self.subTest(kind=kind, stage=stage):
                    def reply(where, value):
                        if stage == where:
                            mutate()
                        return value

                    current = self.fx.begin("Each player scries 2.")
                    before = snapshot()
                    setup = getattr(self.host, "main_action_setup", None)
                    if stage in ("show", "decide"):
                        with self.assertRaisesRegex(SemanticChoiceError, "Game changed"):
                            current.resolve(
                                self.host, show=lambda *_: reply("show", None),
                                decide=lambda seat, _: reply("decide", self.fx.split(self.fx.top(seat))),
                            )
                        self.assertIsNotNone(current.pending)
                    else:
                        with self.assertRaisesRegex(GameRuleError, "Game changed"):
                            resolve_clash(
                                self.host, "Clash with an opponent.", "B",
                                choose_opponent=lambda *_: reply("opponent", "D"),
                                choose_bottom=lambda _: reply("placement", True),
                            )
                    self.assertEqual(before, snapshot())
                    self.assertIs(setup, getattr(self.host, "main_action_setup", None))


    def test_repair285_library_LibraryTests_controller(self):
        row = Row(object_id="o", logical_object_id="o@1", controller="B", ref="x")
        live = Row(**vars(row), zone="battlefield", phased_out=False)
        live.controller = "C"
        for phased, expected in ((False, "C"), (True, "B")):
            live.phased_out = phased
            self.assertEqual(subject_groups("ABC", [row], lambda _: live), ((expected, (row,)),))

    def test_repair285_library_LibraryTests_hand(self):
        card = Row(object_id="o", logical_object_id="o@1", owner="B", ref="x",
                   zone="hand", types=())
        query = Row(objects=lambda **_: [card])
        _, plan, _ = _discard_snapshot(query, "B", 1)
        self.assertEqual(plan.options_for("B"), ("x",))
        self.assertEqual(plan.options_for("A"), ())
        card.zone = "library"
        with self.assertRaises(SemanticChoiceError):
            _discard_snapshot(query, "B", 1)
