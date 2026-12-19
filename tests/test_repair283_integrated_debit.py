import json
import unittest
from unittest.mock import patch


class PaidSourceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from tests import test_zack_fair_c10 as zack

        class Fixture(zack.ZackFairC10Tests):
            pass

        build = zack.build_fixture_database

        def include_voidwalker(paths, db):
            data = json.loads((zack.ROOT / "tests/fixtures/bargain-cards.json").read_bytes())
            data["cards"] = [c for c in data["cards"] if c["name"] == "Dauthi Voidwalker"]
            void_oracle = {c["oracle_id"] for c in data["cards"]}
            data["rulings"] = [r for r in data["rulings"] if r.get("oracle_id") in void_oracle]
            extra = zack.Path(db).parent / "void.json"
            extra.write_text(json.dumps(data), encoding="utf8")
            return build([*paths, extra], db)

        with patch.object(zack, "build_fixture_database", include_voidwalker):
            Fixture.setUpClass()
        cls.addClassCleanup(Fixture.tearDownClass)
        cls.f = Fixture()

    def prepare_source(self, competing=False):
        f = self.f
        game = f.session(930298)
        source = f.add(game.engine, "Zack Fair")
        target = f.add(game.engine, "Generic Bound Body")
        source.counters.update(lore=1, charge=3)
        if competing:
            walker = f.add(game.engine, "Dauthi Voidwalker", seat="B")
            game.engine.create_token("B", name="", copy_of=walker.ref, reason="replacement order")
        f.prepare(game, mana={"C": 1})
        f.checkpoint(game)
        f.priority(game, "A")
        ability, = [a for a in game.engine._activated_abilities(source) if a.sacrifice_source]
        command = {"action_id": f"activate:{source.ref}:{ability.ability_id}",
                   "targets": [target.ref], "pay": "auto"}
        return game, source.object_id, target.object_id, command

    def test_resumed(self):
        from tests.test_fixed_activated_zone_change_costs import FixedActivatedZoneChangeCostRuntimeTests
        game, source, target, command = self.prepare_source(True)
        self.assertTrue(game.act("pilot:A", command).ok)
        self.assertEqual(game.state.pending_decision.kind, "replacement.order")
        self.assertEqual(game.state.cards[source].counters, {"lore": 1, "charge": 3})
        game = self.f.replay(game, load=True)
        FixedActivatedZoneChangeCostRuntimeTests.choose_replacements(game)
        self.assertEqual(game.state.cards[source].zone, "exile")
        self.f.resolve(game)
        self.assertEqual(game.state.cards[target].counters, {"lore": 1, "charge": 3})
        self.f.replay(game, load=True)

    def test_bad_receipt_rolls_back_then_normal(self):
        from quorune.rules import sacrificed_source_inheritance as owner
        from quorune.record import authoritative_state_hash
        game, source, target, command = self.prepare_source()
        capture = owner.capture

        def stale(*args):
            facts = capture(*args)
            if facts:
                facts[owner.CONTEXT]["counters"] = [("charge", 3)]
            return facts

        before = authoritative_state_hash(game.state)
        with patch.object(owner, "capture", stale):
            self.assertFalse(game.act("pilot:A", command).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        self.assertTrue(game.act("pilot:A", command).ok)
        self.f.resolve(game)
        self.assertEqual(game.state.cards[target].counters, {"lore": 1, "charge": 3})
