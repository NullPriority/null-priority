import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from common import ROOT
from recipient_result_fixture import RecipientResultFixture
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.native_rules import native
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.opponents_attacked import CAPABILITY, OpponentsAttacked, opponents_attacked
from scripts.build_test_database import build_fixture_database


class BattlefrontTests(RecipientResultFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        folder = Path(cls.temporary.name)
        base = json.loads((ROOT / "tests/fixtures/bound-effect-program-cards.json").read_bytes())
        body = dict(base["cards"][0], name="Declaration Probe", type_line="Creature — Elf",
                    oracle_id="00000000-0000-4000-8000-000000562313", mana_cost="{G}", cmc=1,
                    oracle_text="", power="2", toughness="2", keywords=[], colors=["G"], color_identity=["G"])
        fixture = folder / "battle.json"
        fixture.write_text(json.dumps({**base, "cards": [*base["cards"], body]}), encoding="utf-8")
        db = folder / "battle.sqlite3"
        build_fixture_database([fixture, ROOT / "tests/fixtures/precons-wave2-cards.json",
                                ROOT / "tests/fixtures/precons-finish-cards.json"], db)
        cls.db = CardDatabase(db)
        cls.registry = load_default_capability_registry()
        commander = "Generic Bound Commander"
        cls.deck = DeckDefinition("Battle", [DeckEntry(commander, 1, "commander"),
                                              DeckEntry("Generic Bound Plains", 30)], [commander])

    def play(self, name, *, rollback=False):
        game = self.session(562313)
        source = self.add(game.engine, name)
        first = self.add(game.engine, "Declaration Probe", ref="ONE")
        second = self.add(game.engine, "Declaration Probe", ref="TWO")
        bench = self.add(game.engine, "Declaration Probe", ref="BENCH")
        foreign = self.add(game.engine, "Declaration Probe", ref="OTHER", seat="D")
        self.assert_closed(game, source)
        self.prepare(game)
        self.checkpoint(game)
        if rollback:
            self.until(game, lambda s: s.state.pending_decision is not None
                       and s.state.pending_decision.kind == "combat.attackers")
            before = authoritative_state_hash(game.state)
            invalid = {"action_id": "attack", "attackers": {source.ref: "B", first.ref: "A"}}
            self.assertFalse(game.act("pilot:A", invalid).ok)
            self.assertEqual(before, authoritative_state_hash(game.state))
            self.assertEqual(0, opponents_attacked(game.state, "A"))
        self.attack(game, [(source, "B"), (first, "B"), (second, "C")])
        self.assertEqual(1, self.trigger_count(game, source))
        if rollback:
            game = self.replay(game, load=True)
        player = game.state.players["A"]
        life, hand = player.life, len(player.zones["hand"])
        exile = sum(c.zone == "exile" for c in game.state.cards.values())
        self.settle(game)
        player = game.state.players["A"]
        if name.startswith("Kurn"):
            self.assertEqual(life - 2, player.life, "attack count mismatch")
            self.assertEqual(hand + 2, len(player.zones["hand"]))
            for oid in player.zones["hand"][-2:]:
                self.assertNotIn(game.state.cards[oid].ref, json.dumps(game.packet("pilot:D", full=True)))
        elif name.startswith("Korok"):
            for stat in ("power", "toughness"):
                self.assertEqual([4, 4, 4, 2], [game.engine._numeric_stat(c.object_id, stat)
                                                  for c in (source, first, bench, foreign)])
        else:
            self.assertEqual(exile + 2, sum(c.zone == "exile" for c in game.state.cards.values()))
        self.assertEqual(0, opponents_attacked(game.state, "D"))
        self.replay(game, load=True)

    def test_beacon_choice_rollback_replay(self):
        game = self.session(562314)
        source = self.add(game.engine, "The Beacon of Kahless")
        attackers = [self.add(game.engine, "Declaration Probe", ref=r) for r in ("ONE", "TWO", "THREE")]
        self.assert_closed(game, source)
        self.prepare(game)
        self.checkpoint(game)
        self.attack(game, list(zip(attackers, "BBC")))
        self.priority(game, "A")
        command = {"action_id": f"activate:{source.ref}:ab2", "pay": "auto"}
        before = authoritative_state_hash(game.state)
        for choice in ({"U": 1, "G": 1}, {"C": 2}, {"G": 3}):
            self.assertFalse(game.act("pilot:A", dict(command, mana_output=choice)).ok)
            self.assertEqual(before, authoritative_state_hash(game.state))
        result = game.act("pilot:A", dict(command, mana_output={"U": 2}))
        self.assertTrue(result.ok, result.summary)
        self.assertTrue(game.state.cards[source.object_id].tapped)
        self.assertEqual(2, game.state.players["A"].mana_pool["U"])
        self.replay(game, load=True)

    def test_beacon_mutation_and_withdrawal(self):
        from quorune.public_quantity_mana_model import PublicQuantityManaOutput
        out = PublicQuantityManaOutput("choose_one", tuple(sorted("WUBRG")), OpponentsAttacked())
        self.assertEqual(out, PublicQuantityManaOutput.from_dict(out.to_dict()))
        with self.assertRaises(ValueError):
            PublicQuantityManaOutput.from_dict(dict(out.to_dict(), selection="combination"))
        self.assert_requires_capability("66fc3c1e-acea-46eb-8af8-b0740f006add", CAPABILITY)

    def test_battle_goad_runtime_metadata(self):
        from unittest.mock import Mock
        from quorune.effect_runtime.state_and_permissions import _apply_goad
        from quorune.errors import GameRuleError
        host = Mock()
        effect = {"op": "goad", "cards": [], "attack_history_targets": 1, "_runtime_source": {}}
        args = dict(actor="A", operation="goad", reason="trigger")
        self.assertEqual((), _apply_goad(host, effect, **args))
        with self.assertRaisesRegex(GameRuleError, "Malformed attack trigger goad targets"):
            _apply_goad(host, {**effect, "card": "extra"}, **args)
        host._resolve_object.assert_not_called()

    def test_battle_target_limits_rollback_replay(self):
        for goad, name in enumerate(("Martok, Hero of the Empire", "Galvanizing Tenor")):
            with self.subTest(name=name):
                game = self.session(562315 + goad)
                source = self.add(game.engine, name)
                a, b = [self.add(game.engine, "Declaration Probe", ref=r) for r in ("ONE", "TWO")]
                other = self.add(game.engine, "Declaration Probe", ref="OTHER", seat="C")
                self.assert_closed(game, source)
                self.prepare(game)
                self.checkpoint(game)
                self.attack(game, [(source, "B"), (a, "B"), (b, "C")])
                before = authoritative_state_hash(game.state)
                for refs in ([source.ref, a.ref, b.ref], [a.ref, a.ref],
                             [other.ref] if not goad else ["B"]):
                    self.assertFalse(game.act("pilot:A", {"action_id": "choose", "targets": refs}).ok)
                    self.assertEqual(before, authoritative_state_hash(game.state))
                chosen = [a, other if goad else b]
                result = game.act("pilot:A", {"action_id": "choose", "targets": [c.ref for c in chosen]})
                self.assertTrue(result.ok, result.summary)
                game = self.replay(game, load=True)
                self.settle(game)
                for c in (source, a, b, other):
                    current = game.state.cards[c.object_id]
                    if goad:
                        self.assertEqual(["A"] if c in chosen else [], [g.player for g in current.goaded_by])
                    else:
                        self.assertEqual(int(c in chosen), current.counters.get("+1/+1", 0))
                self.replay(game, load=True)

    def test_batch_counter_source_stays_home(self):
        game = self.session(562317)
        source = self.add(game.engine, "Martok, Hero of the Empire")
        a, b = [self.add(game.engine, "Declaration Probe", ref=r) for r in ("ONE", "TWO")]
        self.assert_closed(game, source)
        self.prepare(game)
        self.checkpoint(game)
        self.attack(game, [(a, "B"), (b, "B")])
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:A", {"action_id": "choose", "targets": [a.ref, b.ref]}).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        result = game.act("pilot:A", {"action_id": "choose", "targets": [source.ref]})
        self.assertTrue(result.ok, result.summary)
        self.settle(game)
        self.assertEqual([1, 0, 0], [game.state.cards[c.object_id].counters.get("+1/+1", 0)
                                     for c in (source, a, b)])
        self.replay(game, load=True)

    def test_battle_target_withdrawal_and_mutation(self):
        from quorune.compiler.opponents_attacked import battle_target_result
        from quorune.rules.any_number_target_shapes import any_number_target_node_capabilities
        for goad, oid in enumerate(("d17c3079-372d-4e4f-8214-12a9893088ff", "d974fee0-7d20-465c-a7e3-bc361e241cd4")):
            self.assert_requires_capability(oid, CAPABILITY)
            _, effects, schema, mechanics = battle_target_result(goad=goad)
            schema["attack_limit"]["schema_version"] = True
            self.assertFalse(any_number_target_node_capabilities(
                effects=effects, target_schema=schema, mechanic_ids=mechanics))

    def test_battle_normal_action(self):
        for name in ("Kurn, Son of Mogh", "Korok, Liberated Rage", "Worf, Defiant Commander"):
            with self.subTest(name=name):
                self.play(name)

    def test_battle_rollback_replay(self):
        self.play("Kurn, Son of Mogh", rollback=True)

    def test_battle_native_parity(self):
        rows = [("A", "player", "B"), ("A", "battle", "battle-1"), ("C", "player", "D"),
                ("A", "planeswalker", "walker-1"), ("A", "player", "B"), ("A", "player", "gone")]
        self.assertEqual(2, native.opponents_attacked("A", rows))
        self.assertEqual(1, native.opponents_attacked("C", rows))
        self.assertEqual(0, native.opponents_attacked("A", []))

    def test_battle_rejection(self):
        for invalid in (("A", "player", "A"), ("A", "permanent", "B"), ("A", "player", "")):
            with self.assertRaises(ValueError):
                native.opponents_attacked("A", [invalid])
        with self.assertRaises(ValueError):
            OpponentsAttacked.from_dict({**OpponentsAttacked().to_dict(), "schema_version": True})

    def test_battle_withdrawal(self):
        for oid in ("2a078705-4afe-4887-94cc-f12f4690fb01", "2f0bad22-a3f5-4b2b-96bf-ff1473e2262d",
                    "a7fcdbab-491f-40d9-be40-409af0d6c3f5"):
            with self.subTest(oid=oid):
                self.assert_requires_capability(oid, CAPABILITY)

    def test_battle_mutation(self):
        with patch("quorune.native_rules.native.opponents_attacked", return_value=3):
            with self.assertRaisesRegex(AssertionError, "attack count mismatch"):
                self.play("Kurn, Son of Mogh")
