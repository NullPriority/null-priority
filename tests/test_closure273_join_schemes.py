import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from quorune.errors import GameRuleError
from quorune.maximum_hand_size import effective_maximum_hand_size
from quorune.schemes import Function, SchemeText
from quorune.vanguard import VanguardEngine
from tests.test_schemes import BLANK, table
from tests.test_vanguard_avatar import EmptyCatalog, enter, fixture


class JoinedVariants(unittest.TestCase):
    def test_bottom(self):
        def run():
            host = table(BLANK, BLANK, rumble=True)
            old = host.schemes.plan.command
            for seat in "ABAB":
                host.set_scheme_in_motion(seat)
            before = host.schemes
            host._grant_priority("C")
            with patch.object(host, "pump"), patch.object(
                    host.turn_priority, "grant_stabilized_priority") as grant:
                for seat in "AB":
                    decision = host.state.pending_decision
                    self.assertEqual(list(decision.payload_by_actor), [seat])
                    self.assertNotIn("secret-", repr(decision.payload_by_actor))
                    refs = decision.payload_by_actor[seat]["sources"]
                    cap = host.permissions.capability_for("pilot:" + seat)
                    args = dict(principal=cap.principal, token=cap.token, action="order")
                    with self.assertRaises(ValueError):
                        host.submit(**args, payload={"order": refs[:1] * 2})
                    self.assertEqual(host.schemes, before)
                    host.submit(**args, payload={"order": refs[::-1]})
                grant.assert_called_once_with("C")
            for a, b in zip(old, host.schemes.plan.command, strict=True):
                self.assertEqual(b.deck, a.deck[2:] + a.deck[:2][::-1] if a.owner in "AB" else a.deck)
            return host.schemes
        self.assertEqual(run(), run())

    def test_command(self):
        text = SchemeText(True, ((Function.STATIC, "limit"), (Function.ACTIVATED, "life")),
                          oracle_id="test-scheme", extra_maximum=2, life_activation="life")
        host = table(text)
        host.card_db = EmptyCatalog()
        enter(host, "A", "precombat_main", "main")
        host.set_scheme_in_motion("A")
        face, = host.schemes.exposed
        self.assertEqual(effective_maximum_hand_size(host, "A"), 9)
        action = {"source": face.source, "from": "command", "ability": "life"}
        host.state.priority_player = "A"
        with self.assertRaises(GameRuleError), host.transaction():
            host._activate("A", action)
        host.state.players["A"].mana_pool["C"] = 1
        host._activate("A", action)
        self.assertEqual(host.state.players["A"].mana_pool.get("C", 0), 0)
        life = host.state.players["A"].life
        host._prepare_stack_resolution()
        self.assertEqual(host.state.players["A"].life, life + 1)
        host.abandon_scheme(face.source)
        self.assertEqual(effective_maximum_hand_size(host, "A"), 7)
        self.assertNotIn(face.source, host.state.cards)
        with self.assertRaises(ValueError):
            host._activate("A", action)

    def test_deal(self):
        for names in ("AB", "ABC"):
            plan, bindings, state = fixture(names)
            with self.assertRaises(ValueError):
                VanguardEngine.deal(EmptyCatalog(), state.transaction_snapshot(), plan=plan,
                                    bindings=bindings + bindings[:1])
            host = VanguardEngine.deal(EmptyCatalog(), state, plan=plan, bindings=bindings)
            self.assertEqual(len(host.table.public_avatars()), len(names))
            self.assertEqual([state.players[s].life for s in "AB"], [23, 18])
            self.assertEqual([len(state.players[s].zones["hand"]) for s in "AB"], [9, 6])
            self.assertEqual(effective_maximum_hand_size(host, "B"), 6)
            with tempfile.TemporaryDirectory() as folder:
                path = Path(folder) / "table.json"
                host.save(path)
                resumed = VanguardEngine.load(EmptyCatalog(), path, plan=plan, bindings=bindings)
                self.assertEqual(resumed.table.public_avatars(), host.table.public_avatars())
                with self.assertRaises(GameRuleError), resumed.transaction():
                    resumed.state.cards["vA"].controller = "B"
                self.assertEqual(resumed.state.cards["vA"].controller, "A")

    def test_redraw(self):
        plan, bindings, state = fixture()
        host = VanguardEngine.deal(EmptyCatalog(), state, plan=plan, bindings=bindings)
        for penalty in (0, 1):
            for seat in plan.turn_order:
                decision = host.state.pending_decision
                self.assertEqual(decision.actors, [seat])
                payload = decision.payload_by_actor[seat]
                size = 9 if seat == "A" else 6
                self.assertEqual(payload["if_mulligan"]["draw"], size)
                self.assertEqual(payload["if_mulligan"]["bottom"], penalty)
                cap = host.permissions.capability_for("pilot:" + seat)
                host.submit(token=cap.token, principal=cap.principal, action="mulligan",
                            payload={"override_reason": "No lands or mana sources in hand"})
            for seat in plan.turn_order:
                player = host.state.players[seat]
                self.assertEqual(len(player.zones["hand"]), 9 if seat == "A" else 6)
                self.assertEqual(player.mulligan_penalty, penalty)
        cap = host.permissions.capability_for("pilot:" + plan.first)
        host.submit(token=cap.token, principal=cap.principal, action="keep")
        self.assertEqual(host.state.pending_decision.kind, "mulligan.bottom")

    def test_upkeep(self):
        plan, bindings, state = fixture(abilities=True)
        host = VanguardEngine.deal(EmptyCatalog(), state, plan=plan, bindings=bindings)
        enter(host, "A", "beginning", "upkeep")
        host._log(None, "step.begin", "Upkeep")
        host._enter_step(phase="beginning", step="upkeep", active="A")
        self.assertEqual([item.source_object_id for item in host.state.stack], ["vA"])
        self.assertEqual(effective_maximum_hand_size(host, "A"), 10)
        with self.assertRaises(GameRuleError):
            host._enter_step(phase="beginning", step="upkeep", active="A")
