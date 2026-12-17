from dataclasses import replace
import unittest

from quorune.commander import commander_damage_losers
from quorune.commander_cast_counts import command_zone_tax
from quorune.damage import damage_proposal, resolve_damage_batch
from quorune.draft import DraftSession, Instruction
from quorune.errors import GameRuleError
from quorune.model import GameConfig
from quorune.session import CommanderSession
from quorune.variant_setup import Profile
from tests import test_repair276_integrated_commander as physical
from tests.test_draft import SEATS, boosters, finish, submit


class Review(unittest.TestCase):
    def setUp(self):
        self.fixture = physical.PhysicalDraft()
        self.fixture.setUp()

    def test_recast(self):
        db = self.fixture.db
        db.cards["Lead"] = replace(db.cards["Lead"], mana_cost="{1}", mana_value=1)

        def run():
            engine = self.fixture.open_table().engine
            engine.permissions.invalidate_current()
            state = engine.state
            state.pending_decision = None
            state.active_player = state.priority_player = "A"
            state.phase, state.step = "precombat_main", "main"
            first, second = state.players["A"].zones["command"]

            def cast(key, amount):
                state = engine.state
                state.players["A"].mana_pool["C"] = amount
                state.priority_player = "A"
                engine._cast("A", {"card": state.cards[key].ref, "pay": "auto"})
                self.assertEqual(sum(state.players["A"].mana_pool.values()), 0)
                engine._begin_resolve_item(state.stack[-1], (), "battlefield")
                self.assertEqual(state.cards[key].zone, "battlefield")

            cast(first, 1)
            engine.move_card(first, "command", reason="review return")
            with self.assertRaises(GameRuleError):
                with engine.transaction():
                    cast(first, 1)
            self.assertEqual([command_zone_tax(engine.state, "A", engine.state.cards[k])
                              for k in (first, second)], [2, 0])
            cast(first, 3)
            cast(second, 1)

            def hit(key, amount, suffix):
                resolve_damage_batch(engine, (damage_proposal(
                    engine, proposal_id="review-" + suffix, actor="A",
                    source_ref=engine.state.cards[key].ref, target="B",
                    amount=amount, combat=True, reason="draft review",
                ),))

            hit(first, 20, "a")
            hit(second, 1, "b")
            self.assertNotIn("B", commander_damage_losers(engine.state))
            with self.assertRaisesRegex(RuntimeError, "abort"):
                with engine.transaction():
                    hit(first, 1, "c")
                    self.assertIn("B", commander_damage_losers(engine.state))
                    raise RuntimeError("abort")
            self.assertNotIn("B", commander_damage_losers(engine.state))
            hit(first, 1, "c")
            self.assertIn("B", commander_damage_losers(engine.state))
            return (engine.state.players["A"].commander_casts,
                    engine.state.players["B"].commander_damage_received)

        self.assertEqual(run(), run())

    def test_repair279_commander_Review_order(self):
        profile = Profile.CONSPIRACY_DRAFT
        draft = DraftSession.open(profile, SEATS, boosters(profile, 4), seed=13, instructions=(
            ("1-0-0", Instruction.FACE_UP), ("1-3-1", Instruction.FACE_UP),
            ("1-2-2", Instruction.REVEAL_COLOR),
        ))
        pending = submit(submit(submit(draft)))
        options = dict(face_up_outcomes=(("A", "1-0-0", False), ("A", "1-3-1", True)),
                       colors=(("1-2-2", "B"),))
        for bad in (("A", True), ("A", 3), ("B", 0)):
            with self.assertRaises(ValueError):
                pending.settle(reveal_positions=(bad,), **options)
        result = pending.settle(reveal_positions=(("A", 1),), **options)
        self.assertEqual(result.view()["notes"][0].color, "B")
        self.assertEqual(finish(result).pools(), finish(pending.settle(**options)).pools())
        with self.assertRaises(ValueError):
            replace(result, notes=(result.notes[0]._replace(color="R"),)).view()

    def test_repair279_commander_Review_pool(self):
        from quorune.deck import MatchPool
        from quorune.carddb import CardDatabase
        from tests.common import DB_PATH
        db = CardDatabase(DB_PATH)
        self.addCleanup(db.close)
        groups = {(s,): (MatchPool("constructed", ("Forest",) * 60), (range(60),))
                  for s in SEATS}
        with self.assertRaisesRegex(ValueError, "placements"):
            CommanderSession.create_private_match(
                db, groups, config=GameConfig(format_name="ordinary"),
                conspiracy_draft={s: () for s in SEATS},
            )

    def test_repair279_commander_Review_supplement(self):
        from quorune.commander_pairing import DraftPoolPolicy
        from types import SimpleNamespace
        from collections import Counter
        name = "The Prismatic Piper"
        inventory = SimpleNamespace(records={name: self.fixture.db.cards["Lead"]},
                                    counts=Counter({name: 60}))
        pool = DraftPoolPolicy(frozenset({"cmm"}), ("lead",) * 59, (name,))
        with self.assertRaisesRegex(ValueError, "canonical"):
            pool.check_pool(inventory, Counter({name: 1}))
