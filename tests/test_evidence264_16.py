"""CR 113 and 115 regression witnesses for ordinary removal and announced targets."""

import unittest
from itertools import permutations

import test_any_number_targets as any_number
import test_mandatory_single_stack_target_changes as changes
from quorune.continuous_effect_model import ContinuousEffect, ContinuousOperation, Layer
from quorune.continuous_effects import CharacteristicState, evaluate_continuous_effects
from quorune.record import authoritative_state_hash
from quorune.stack_target_change_model import matches_announced_stack_target


class AbilityAndTargetTests(unittest.TestCase):
    def fixture(self, base):
        class Isolated(base):
            pass

        Isolated.setUpClass()
        self.addCleanup(Isolated.tearDownClass)
        return Isolated()

    def test_absorb_removal_clears_every_instance_before_a_fresh_grant(self):
        def effect(name, stamp, op, value):
            return ContinuousEffect(
                effect_id=name, source_id=name, layer=Layer.ABILITY, sublayer="6",
                timestamp=stamp, operations=(ContinuousOperation(op, value),),
            )

        early = effect("z", 1, "add_ability", "Absorb 1")
        lose = effect("m", 2, "remove_ability", "Absorb")
        late = effect("a", 3, "add_ability", "Absorb 2")
        for effects, expected in (
            ((early,), ["Absorb 1", "Absorb 1"]),
            ((early, lose), []),
            ((early, lose, late), ["Absorb 2"]),
        ):
            for order in permutations(effects):
                state = CharacteristicState("Body", controller="B", card_types={"creature"},
                                            abilities=["Absorb 1", "Vigilance"])
                result = evaluate_continuous_effects(state, list(order), context={
                    "object_id": "body", "logical_object_id": "body@0",
                    "controller": "B", "owner": "B", "zone": "battlefield",
                })
                self.assertCountEqual(["Vigilance", *expected], result.characteristics["abilities"])

    def test_actual_target_count_after_rejected_duplicate_or_wrong_zone(self):
        f = self.fixture(any_number.AnyNumberTargetTests)
        for count in (0, 1, 2):
            with self.subTest(count=count):
                game = f.session(2641600 + count)
                spell = f.add(game.engine, "Generic Any Tap", zone="hand")
                bodies = [f.add(game.engine, "Generic Bound Body", seat=seat, ref="body-" + seat)
                          for seat in "BD"]
                dead = f.add(game.engine, "Generic Bound Body", seat="C", zone="graveyard", ref="dead")
                private = f.add(game.engine, "Generic Bound Growth", seat="C", zone="hand")
                f.prepare(game, mana={"U": 1})
                f.checkpoint(game)
                action = f.action(game, spell)
                self.assertGreaterEqual(action["target_schema"]["groups"][0]["max"], 2)
                command = {"action_id": action["id"], "pay": "auto"}
                for invalid in ([bodies[0].ref] * 2, [dead.ref], ["D"]):
                    f.reject(game, {**command, "targets": invalid})
                chosen = [body.ref for body in bodies[:count]]
                result = game.act("pilot:A", {**command, "targets": chosen})
                self.assertTrue(result.ok, result.summary)
                game = f.replay(game, load=True)
                item, = game.state.stack
                self.assertEqual(chosen, item.targets)
                self.assertEqual(count > 0, matches_announced_stack_target(item))
                self.assertIsNone(f.resolve(game))
                for body in bodies:
                    self.assertEqual(body.ref in chosen, game.state.cards[body.object_id].tapped)
                f.private_replay(game, private)

    def test_counterspell_self_retarget_rejected_before_and_after_reload(self):
        f = self.fixture(changes.MandatorySingleStackTargetChangeTests)
        game = f.session(2641605)
        shock = f.add(game.engine, "Shock", zone="hand")
        counter = f.add(game.engine, "Counterspell", seat="B", zone="hand")
        change = f.add(game.engine, "Deflection", seat="C", zone="hand")
        f._lands(game, "B", ("Island", "Island"))
        f._lands(game, "C", ("Island", "Forest", "Forest", "Forest"))
        f.prepare(game, mana={"R": 1})
        f.checkpoint(game)
        f.cast(game, "A", shock, ["D"])
        old = f._spell(game, shock).ref
        f.cast(game, "B", counter, [old])
        subject = f._spell(game, counter).ref
        f.cast(game, "C", change, [subject])
        legal = f._spell(game, change).ref
        self.assertEqual((legal,), f._choice(game, "C"))
        for _ in range(2):
            before = authoritative_state_hash(game.state), len(game.commands)
            result = game.act("pilot:C", {"action_id": "choose", "targets": [subject]})
            self.assertFalse(result.ok, result.summary)
            self.assertEqual(before, (authoritative_state_hash(game.state), len(game.commands)))
            self.assertEqual([old], f._item(game, subject).targets)
            game = f.replay(game, load=True)
        f._choose(game, "C", legal)
        self.assertEqual([legal], f._item(game, subject).targets)
        self.assertIsNone(f.resolve(game))
        self.assertEqual(38, game.state.players["D"].life)
        f.replay(game, load=True)
