"""CR 702.39b, 702.47c/e. Observe object identity across real session commands."""

import scenario_protocol_fixture as scenario
import json
from pathlib import Path
import tempfile
import unittest

from common import ROOT
import test_provoke_rules as combat
import test_splice as splice
from quorune.carddb import CardDatabase
from quorune.damage_turn_history import red_noncombat_damage
from quorune.deck import DeckDefinition, DeckEntry
from quorune.rules.capabilities import load_default_capability_registry
from scripts.build_test_database import build_fixture_database


class SpellIdentityTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        splice.SpliceRuntimeTests.setUpClass()
        cls.addClassCleanup(splice.SpliceRuntimeTests.tearDownClass)

    def test_named_damage_belongs_to_host_and_disappears_on_recast(self):
        game = splice.SpliceRuntimeTests()
        session = game.session(7024747)
        host = game.add(session.engine, "Reach Through Mists", zone="hand")
        ray = game.add(session.engine, "Glacial Ray", zone="hand")
        self.assertTrue(game.db.lookup("Glacial Ray", fuzzy=False).oracle_text.startswith(
            "Glacial Ray deals 2 damage to any target."))
        game.fund(session, {"U": 1, "R": 1, "C": 1})
        game.start_splice(session, host)
        game.add_splice(session, ray)
        for viewer in "BCD":
            self.assertNotIn(ray.ref, json.dumps(session.packet("pilot:" + viewer, full=True)))
        game.reject(session, action_id="cast", targets=[], pay="auto")
        result = session.act("pilot:A", {"action_id": "cast", "targets": ["B"], "pay": "auto"})
        self.assertTrue(result.ok, result.summary)
        session = game.replay(session, load=True)
        incarnation = session.state.cards[host.object_id].logical_object_id
        self.assertIsNone(game.resolve(session))
        damage, = (e for e in session.state.turn_history.events if e.kind == "player_damaged")
        self.assertEqual((incarnation, "B", 2), (damage.object_incarnation, damage.target, damage.amount))
        self.assertNotEqual(session.state.cards[ray.object_id].logical_object_id, damage.object_incarnation)
        self.assertEqual(0, red_noncombat_damage(session.state, "A"))
        self.assertEqual(38, session.state.players["B"].life)
        self.assertEqual("hand", session.state.cards[ray.object_id].zone)
        self.assertEqual("graveyard", session.state.cards[host.object_id].zone)
        game.replay(session)

        # Set up the return separately. Each cast replays from its own checkpoint.
        session.engine.move_card(host.object_id, "hand", log=False)
        game.fund(session, {"U": 1})
        game.cast(session, "A", host)
        self.assertNotEqual(incarnation, session.state.cards[host.object_id].logical_object_id)
        before = len(session.state.players["A"].zones["hand"])
        self.assertIsNone(game.resolve(session))
        self.assertEqual(before + 1, len(session.state.players["A"].zones["hand"]))
        self.assertEqual(38, session.state.players["B"].life)
        self.assertEqual(1, sum(e.kind == "player_damaged" for e in session.state.turn_history.events))
        self.assertEqual("graveyard", session.state.cards[host.object_id].zone)
        game.replay(session, load=True)


class RepeatedProvokeTests(unittest.TestCase):
    register_fixture_cards_on_add = True
    session = combat.ProvokeTests.session
    add = combat.ProvokeTests.add
    prepare = combat.ProvokeTests.prepare
    checkpoint = combat.ProvokeTests.checkpoint
    actions = combat.ProvokeTests.actions
    priority = combat.ProvokeTests.priority
    attack = combat.ProvokeTests.attack
    advance = combat.ProvokeTests.advance
    resolve = combat.ProvokeTests.resolve
    blockers = combat.ProvokeTests.blockers
    block = combat.ProvokeTests.block
    replay = combat.ProvokeTests.replay

    @classmethod
    def setUpClass(cls):
        temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(temp.cleanup)
        fixtures = ROOT / "tests/fixtures"
        data = json.loads((fixtures / "provoke-cards.json").read_text(encoding="utf-8"))
        original = next(row for row in data["cards"] if row.get("name") == "Goblin Grappler")
        data["cards"] = [dict(original, name="Double Grappler",
                              oracle_id="5ad507bf-e3ed-4df4-8bcb-b0ee70e0df3a",
                              oracle_text="Provoke\nProvoke")]
        data["source"] = "Synthetic repeated Provoke control"
        data["rulings"] = []
        fixture = Path(temp.name) / "double.json"
        fixture.write_text(json.dumps(data), encoding="utf-8")
        path = Path(temp.name) / "double.sqlite3"
        build_fixture_database([fixtures / "bound-effect-program-cards.json",
                                fixtures / "provoke-cards.json", fixture], path)
        cls.db = CardDatabase(path)
        cls.addClassCleanup(cls.db.close)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Repeated Provoke", [DeckEntry("Generic Bound Commander", 1, "commander"),
                                  DeckEntry("Generic Bound Plains", 30)], ["Generic Bound Commander"])

    def test_one_attacker_selects_and_resolves_two_optional_targets(self):
        for index, second in enumerate(("apply", "decline")):
            with self.subTest(second=second):
                session = self.session(702390 + index)
                attacker = self.add(session.engine, "Double Grappler")
                attacker.acquired_control_turn_count = -1
                bears = [self.add(session.engine, "Grizzly Bears", seat="B", ref=f"bear-{i}")
                         for i in range(2)]
                for bear in bears:
                    bear.tapped = True
                scenario.prepare_checkpoint(self, session)
                self.attack(session, {attacker.ref: "B"})
                targets = [bear.ref for bear in bears]
                for _ in range(5):
                    kind = session.state.pending_decision.kind
                    if kind == "trigger.order":
                        batch = session.state.pending_trigger_batches[0]
                        command = {"action_id": "order", "triggers": [t.ref for t in batch.items]}
                    elif kind == "semantic.target":
                        command = {"action_id": "choose", "targets": [targets.pop()]}
                    else:
                        break
                    result = session.act("pilot:A", command)
                    self.assertTrue(result.ok, result.summary)
                self.assertFalse(targets)
                self.assertEqual(2, len(session.state.stack))
                for choice in ("apply", second):
                    self.assertIsNotNone(self.resolve(session))
                    result = session.act("pilot:A", {"action_id": "choose", "choice": choice})
                    self.assertTrue(result.ok, result.summary)
                self.assertIsNone(self.resolve(session))
                session = self.replay(session, load=True)
                required = session.state.combat.blocking_requirements
                ready = [b for b in bears if not session.state.cards[b.object_id].tapped]
                self.assertEqual(2 - index, len(ready))
                self.assertCountEqual([(attacker.object_id, b.object_id) for b in ready],
                                      [(r.attacker.object_id, r.blocker.object_id) for r in required])
                self.blockers(session)
                blocks = {b.ref: [attacker.ref] for b in ready}
                for omitted in ready:
                    self.block(session, {k: v for k, v in blocks.items() if k != omitted.ref}, valid=False)
                self.block(session, blocks)
                self.replay(session)
