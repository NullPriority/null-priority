"""Resolution and payment boundaries for CR 702.95c, 107a, 108a-b and 110b."""

import scenario_protocol_fixture as scenario
import unittest

from engine_advance_support import resolve_top_stack_item
import test_fixed_counter_keyword_activations as counters
import test_fixed_keyword_event_effects as exploit
import test_prowess_rules as prowess
import test_soulbond as soulbond
from test_recovered265_05 import witness
from quorune.record import authoritative_state_hash
from quorune.zone_trigger_events import ZoneTransitionKind


class KeywordResolutionTests(unittest.TestCase):
    def test_unpaired_soulbond_checks_current_control_of_each_endpoint(self):
        with witness(soulbond.SoulbondRuntimeTests) as f:
            for change_source in (True, False):
                for restore in (True, False):
                    with self.subTest(change_source=change_source, restore=restore):
                        game = f.session(702095268)
                        engine = game.engine
                        source = f.add(engine, "Wingcrafter", ref="pending-wing")
                        entrant = f.add(engine, "Generic Bound Body", zone="hand", ref="new-body")
                        f.add(engine, "Generic Bound Body", ref="other-body")
                        f.prepare(game, mana={"W": 4, "C": 12})
                        f.cast(game, "A", entrant)
                        f.resolve_spell(game, entrant)
                        self.assertEqual("A", game.state.stack[-1].controller)
                        oid = (source if change_source else entrant).object_id
                        engine.change_control(oid, "B", reason="Temporary control")
                        self.assertEqual("B", game.state.cards[oid].controller)
                        if restore:
                            engine.change_control(oid, "A", reason="Return before resolution")
                        f.checkpoint(game)
                        decision = f.resolve(game)
                        if restore:
                            self.assertEqual("semantic.choice", decision.kind)
                            result = game.act("pilot:A", {"action_id": "choose", "cards": [entrant.ref]})
                            self.assertTrue(result.ok, result.summary)
                            self.assertIsNone(f.resolve(game))
                        else:
                            self.assertIsNone(decision)
                        self.assertEqual(int(restore), len(game.state.soulbond_pairs or ()))
                        for endpoint in (source, entrant):
                            current = game.state.cards[endpoint.object_id]
                            self.assertEqual(restore, "flying" in engine._combat_keywords(current))
                        f.replay(game, load=True)

    def test_outlast_rejects_tapped_or_response_and_pins_paid_source(self):
        with witness(counters.FixedCounterKeywordRuntimeTests) as f:
            for mode in ("response", "tapped", "blink", "ordinary"):
                with self.subTest(mode=mode):
                    game = f.session(702107268, players=4)
                    engine = game.engine
                    card, _, ability = f.stage_keyword(
                        game, name="Abzan Battle Priest", source_zone="battlefield", ref="priest"
                    )
                    card.tapped = mode == "tapped"
                    stack = (f.ordinary_stack_item(visibility=list(engine.seats)),) if mode == "response" else ()
                    f.prepare_priority(game, mana=1, stack_items=stack)
                    action = f"activate:{card.ref}:{ability.ability_id}"
                    allowed = mode in ("ordinary", "blink")
                    self.assertEqual(allowed, action in f.action_ids(game))
                    before = authoritative_state_hash(game.state)
                    result = game.act("pilot:A", {"action_id": action})
                    self.assertEqual(allowed, result.ok, result.summary)
                    if not allowed:
                        self.assertEqual(before, authoritative_state_hash(game.state))
                        continue
                    self.assertTrue(card.tapped)
                    self.assertEqual(0, game.state.players["A"].mana_pool.get("W", 0))
                    self.assertEqual(0, card.counters.get("+1/+1", 0))
                    if mode == "blink":
                        original = card.logical_object_id
                        engine.move_card(card.object_id, "hand", log=False)
                        engine.move_card(card.object_id, "battlefield", controller="A", log=False)
                        self.assertNotEqual(original, card.logical_object_id)
                    f.pass_until(game, lambda: not game.state.stack)
                    self.assertEqual(int(mode == "ordinary"), card.counters.get("+1/+1", 0))

    def test_counter_either_prowess_occurrence_then_expire_only_surviving_bonus(self):
        with witness(prowess.ProwessRuntimeTests) as f:
            for removed in (0, 1):
                with self.subTest(removed=removed):
                    game = f.session(702108268, players=4)
                    engine = game.engine
                    body = f.add_card(engine, seat="A", name="Double Prowess Fixture",
                                      ref="two-prowess", zone="battlefield")
                    f.register_prowess(engine, body, expected_instances=2)
                    spell = f.prepare_noncreature_cast(engine)
                    refs = [item.ref for item in game.state.pending_trigger_batches[0].items]
                    self.assertEqual(2, len(refs))
                    self.assertNotEqual(*refs)
                    result = game.act("pilot:A", {"action_id": "order", "triggers": refs})
                    self.assertTrue(result.ok, result.summary)
                    self.assertEqual(2, len({item.semantic_key for item in game.state.stack[-2:]}))
                    engine._counter_stack_item(refs[removed], countered_by="B")
                    self.assertEqual([refs[1 - removed]], [item.ref for item in game.state.stack[1:]])

                    def stats():
                        return tuple(engine._numeric_stat(body.object_id, key) for key in ("power", "toughness"))

                    self.assertEqual((1, 2), stats())
                    resolve_top_stack_item(engine)
                    self.assertEqual((2, 3), stats())
                    resolve_top_stack_item(engine)
                    self.assertEqual("battlefield", spell.zone)
                    self.assertEqual((2, 3), stats())
                    engine._finish_cleanup()
                    self.assertEqual((1, 2), stats())

    def test_unrelated_sacrifice_during_response_cannot_pay_exploit(self):
        with witness(exploit.ExploitRuntimeTests) as f:
            game = f.session(702110268)
            engine = game.engine
            source = f.add(engine, "Fell Stinger", zone="hand")
            other = f.add(engine, "Generic Bound Body", ref="other-sacrifice")
            identity = other.logical_object_id
            action = f.ready(game, source, {"B": 1, "C": 2})
            result = scenario.accepted_action(self, game.act, "pilot:A", {"action_id": action["id"], "pay": "auto"})
            for _ in range(12):
                if game.state.cards[source.object_id].zone == "battlefield":
                    break
                result = scenario.accepted_action(self, game.act, game.pending_principals()[0], {"action_id": "pass"})
            self.assertEqual("battlefield", game.state.cards[source.object_id].zone)
            trigger, = game.state.stack
            engine._move_cards_simultaneously(
                [(other.object_id, "graveyard")], reason="Independent sacrifice",
                transition_kinds={other.object_id: ZoneTransitionKind.SACRIFICE},
            )
            self.assertEqual([trigger.ref], [item.ref for item in game.state.stack])
            self.assertIn(identity, [e.object_incarnation for e in engine._current_turn_history("permanent_sacrificed")])
            f.checkpoint(game)
            self.assertEqual("semantic.choice", f.resolve(game).kind)
            result = scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "choose", "cards": []})
            self.assertIsNone(f.resolve(game))
            self.assertFalse(game.state.stack)
            self.assertFalse(any(event.code == "exploit.complete" for event in game.state.events))
            self.assertEqual("battlefield", game.state.cards[source.object_id].zone)
            f.replay(game, load=True)
