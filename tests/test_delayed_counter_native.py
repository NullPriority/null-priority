"""CR122/603.7: actual combat delays counter changes and excludes new objects."""
import json,tempfile,unittest
from pathlib import Path
from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.record import authoritative_state_hash
from scripts.build_test_database import build_fixture_database
from copy import deepcopy
from unittest.mock import patch

from fixture_db_support import attach_fixture_db_deck, write_fixture_card_subset
from quorune.errors import GameRuleError
from quorune.rules import delayed_counter_shapes as watches
from quorune.event_counter_reference import EVENT_COUNTER_CONTEXT


class DelayedCounterNativeTests(InheritedNativeFixture,unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary=tempfile.TemporaryDirectory();path=Path(cls.temporary.name)/'delayed-counters.sqlite3'
        fixtures = ROOT / "tests/fixtures"
        enchantment = write_fixture_card_subset(
            fixtures, cls.temporary.name, "pinned-ci-backfill-part-01-cards.json", {"Love on the Battlefield"},
        )
        support = write_fixture_card_subset(
            fixtures, cls.temporary.name, "current-life-effect-amount-cards.json", {"Doubling Season", "Stifle", "Island"},
        )
        build_fixture_database([enchantment, support, fixtures / "dealt-damage-recipient-cards.json",
            ROOT/'tests/fixtures/bound-effect-program-cards.json',
            ROOT/'tests/fixtures/delayed-counter-action-cards.json'],path)
        attach_fixture_db_deck(
            cls,
            path,
            'Delayed counters',
            commander='Isamaru, Hound of Konda',
            land_count=14,
        )

    def test_actual_clockwork_and_warcrawler_delay_counter_changes_and_skip_the_returned_beetle(self):
        s=self.session(603122001)
        retained=self.add(s.engine,'Clockwork Beetle',ref='actual-retained-clockwork')
        returned=self.add(s.engine,'Clockwork Beetle',ref='actual-blinked-clockwork')
        warcrawler=self.add(s.engine,'Wicker Warcrawler',ref='actual-delayed-warcrawler')
        for card in (retained,returned):card.counters['+1/+1']=2
        for card in (retained,returned,warcrawler):card.acquired_control_turn_count=-1
        blink=self.add(s.engine,'Cloudshift',zone='hand',ref='actual-counter-blink')
        self.add(s.engine,'Plains',ref='counter-blink-mana')
        self.add(s.engine,'Counterspell',seat='C',zone='hand',ref='delayed-counter-private-hand')
        for card in (retained,warcrawler,blink):self.assert_closed(s,card)
        self.prepare(s);self.checkpoint(s)
        self.attack(s,[(retained,'D'),(returned,'D'),(warcrawler,'B')]);self.assertIsNone(self.resolve(s))
        self.assertEqual(3,len(s.state.delayed_triggers))
        self.assertEqual((2,2,0),(s.state.cards[retained.object_id].counters.get('+1/+1',0),
            s.state.cards[returned.object_id].counters.get('+1/+1',0),s.state.cards[warcrawler.object_id].counters.get('-1/-1',0)))
        original=s.state.cards[returned.object_id].logical_object_id
        self.cast(s,'A',blink,[returned.ref]);self.assertIsNone(self.resolve(s))
        self.assertNotEqual(original,s.state.cards[returned.object_id].logical_object_id)
        self.assertEqual(2,s.state.cards[returned.object_id].counters.get('+1/+1',0))
        self.until(s,lambda game:game.state.phase=='combat' and game.state.step=='end_combat'
            and bool(game.state.stack) and not game.state.pending_trigger_batches)
        self.assertEqual(3,len(s.state.stack))
        self.assertEqual((38,34),(s.state.players['D'].life,s.state.players['B'].life))
        self.assertEqual((2,2,0),(s.state.cards[retained.object_id].counters.get('+1/+1',0),
            s.state.cards[returned.object_id].counters.get('+1/+1',0),s.state.cards[warcrawler.object_id].counters.get('-1/-1',0)))
        before=authoritative_state_hash(s.state)
        self.assertFalse(s.act('pilot:D',{'action_id':'choose','pay':True}).ok)
        self.assertEqual(before,authoritative_state_hash(s.state))
        s=self.replay(s,load=True);self.assertIsNone(self.resolve(s))
        self.assertEqual((1,2,1),(s.state.cards[retained.object_id].counters.get('+1/+1',0),
            s.state.cards[returned.object_id].counters.get('+1/+1',0),s.state.cards[warcrawler.object_id].counters.get('-1/-1',0)))
        self.assertEqual((1,5),(s.engine._numeric_stat(retained.object_id,'power'),s.engine._numeric_stat(warcrawler.object_id,'power')))
        self.assertFalse(any(trigger.active for trigger in s.state.delayed_triggers))
        for seat in 'ABD':self.assertNotIn('delayed-counter-private-hand',json.dumps(s.packet('pilot:'+seat,full=True)))
        self.replay(s,load=True)

    def _declare_pair(self, *, first="Grizzly Bears", copies=1, extra=None, resolve=True):
        game = self.session(603070508)
        sources = [self.add(game.engine, "Love on the Battlefield", ref=f"pair-source-{n}") for n in range(copies)]
        attackers = [self.add(game.engine, name, ref=f"pair-attacker-{n}")
                     for n, name in enumerate((first, "Grizzly Bears"))]
        for card in attackers:
            card.acquired_control_turn_count = -1
        for source in sources:
            self.assert_closed(game, source)
        if extra == "Stifle":
            self.add(game.engine, "Stifle", zone="hand")
            self.add(game.engine, "Island")
        elif extra:
            self.assert_closed(game, self.add(game.engine, extra))
        self.prepare(game)
        self.checkpoint(game)
        self.attack(game, list(zip(attackers, ("B", "C"))))
        self.assertEqual(copies, len(game.state.stack))
        self.assertFalse(game.state.delayed_triggers)
        if resolve:
            self.assertIsNone(self.resolve(game))
            self.assertEqual(2 * copies, len(game.state.delayed_triggers))
        return game, sources, attackers

    def _combat_hit(self, game, card, **changes):
        context = {
            "event_id": "committed-hit", "combat": True, "target_kind": "player", "target": "B", "player": "B",
            "source": card.ref, "source_object_id": card.object_id, "source_logical_object_id": card.logical_object_id,
            "amount": 2, **changes,
        }
        batch = []
        watches.collect_combat_counters(game.engine, context, batch)
        return batch

    def _damage_stack(self, game):
        self.until(game, lambda s: bool(s.state.stack) and s.state.pending_decision.kind == "priority")
        self.assertTrue(all("delayed_trigger_ref" in item.context for item in game.state.stack))
        return game.state.stack

    def _finish_combat(self, game):
        self.until(game, lambda s: s.state.phase == "postcombat_main" and not s.state.stack)

    def _counters(self, game, attackers):
        return tuple(game.state.cards[card.object_id].counters.get("+1/+1", 0) for card in attackers)

    def test_attackpair_either(self):
        game, _, pair = self._declare_pair()
        for dealer_set_index, dealers in enumerate((pair[:1], pair[1:], pair)):
            with self.subTest(dealer_set_index=dealer_set_index):
                items = [item for card in dealers for item in self._combat_hit(game, card)]
                self.assertEqual([card.logical_object_id for card in dealers],
                                 [item.context[EVENT_COUNTER_CONTEXT]["logical_object_id"] for item in items])
                self.assertEqual(len(items), len({item.ref for item in items}))
                self.assertEqual((0, 0), self._counters(game, pair))

    def test_attackpair_amount(self):
        game, _, pair = self._declare_pair()
        for amount in (1, 7):
            with self.subTest(amount=amount):
                item, = self._combat_hit(game, pair[0], amount=amount)
                self.assertEqual(amount, item.context["amount"])
                effect, = item.context["dynamic_effects"]
                self.assertEqual(("place_counters", "+1/+1", 1), (effect["op"], effect["counter"], effect["amount"]))

    def test_attackpair_prevention(self):
        game, _, pair = self._declare_pair()
        for changed in ({"amount": 0, "prevented_amount": 3}, {"amount": 0}, {"combat": False}, {"amount": True}):
            with self.subTest(changed=changed):
                self.assertFalse(self._combat_hit(game, pair[0], **changed))
        self.assertEqual(1, len(self._combat_hit(game, pair[0], prevented_amount=2, amount=1)))

    def test_attackpair_recipients(self):
        game, _, pair = self._declare_pair()
        for kind in ("creature", "planeswalker", "battle"):
            with self.subTest(kind=kind):
                self.assertFalse(self._combat_hit(game, pair[0], target_kind="permanent", target="blocker",
                                                  player=None, target_types=[kind]))
        self.assertFalse(self._combat_hit(game, pair[0], target="D"))
        self.assertEqual(1, len(self._combat_hit(game, pair[0], amount=1, source_keywords=["Trample"])))

    def test_attackpair_other(self):
        game, _, pair = self._declare_pair()
        other = self.add(game.engine, "Grizzly Bears", ref="same-name-token")
        other.is_token = True
        self.assertFalse(self._combat_hit(game, other))
        for field in ("source_object_id", "source_logical_object_id", "source"):
            with self.subTest(field=field):
                self.assertFalse(self._combat_hit(game, pair[0], **{field: "different"}))

    def test_attackpair_before_install(self):
        game, _, pair = self._declare_pair(resolve=False)
        self.assertFalse(self._combat_hit(game, pair[0]))
        game.engine._counter_stack_item(game.state.stack[-1].ref, reason="counter parent")
        self.assertFalse(game.state.delayed_triggers)
        self.assertFalse(self._combat_hit(game, pair[0]))

    def test_attackpair_source_removed(self):
        game, sources, pair = self._declare_pair()
        source, = sources
        original = source.logical_object_id
        game.engine.move_card(source.object_id, "graveyard", reason="source leaves")
        items = self._damage_stack(game)
        self.assertEqual(2, len(items))
        for item in items:
            self.assertEqual(("A", source.object_id, original),
                             (item.controller, item.source_object_id, item.context["source_logical_object_id"]))
        self.assertEqual((0, 0), self._counters(game, pair))
        self.assertIsNone(self.resolve(game))
        self.assertEqual((1, 1), self._counters(game, pair))

    def test_attackpair_double_strike(self):
        game, _, pair = self._declare_pair(first="Boros Swiftblade")
        self.assertEqual(2, len(self._damage_stack(game)))
        self.assertEqual(39, game.state.players["B"].life)
        self.assertIsNone(self.resolve(game))
        self.assertEqual((1, 1), self._counters(game, pair))
        second, = self._damage_stack(game)
        self.assertEqual(pair[0].ref, second.context[EVENT_COUNTER_CONTEXT]["reference"])
        self.assertEqual(37, game.state.players["B"].life)
        self._finish_combat(game)
        self.assertEqual((2, 1), self._counters(game, pair))
        self.replay(game, load=True)

    def test_attackpair_multiple(self):
        game, sources, pair = self._declare_pair(copies=2, resolve=False)
        before = len(game.state.players["A"].zones["hand"])
        self.assertIsNone(self.resolve(game))
        self.assertEqual(before + 2, len(game.state.players["A"].zones["hand"]))
        items = self._damage_stack(game)
        self.assertCountEqual([source.object_id for source in sources for _ in pair],
                              [item.source_object_id for item in items])
        self._finish_combat(game)
        self.assertEqual((2, 2), self._counters(game, pair))

    def test_attackpair_on_stack(self):
        game, _, pair = self._declare_pair(first="Boros Swiftblade", extra="Stifle")
        items = self._damage_stack(game)
        self.assertEqual(2, len(items))
        swift = next(item for item in items if item.context[EVENT_COUNTER_CONTEXT]["reference"] == pair[0].ref)
        spell = next(card for card in game.state.cards.values() if card.ref == "stifle")
        self.cast(game, "A", spell, [swift.ref])
        self.assertIsNone(self.resolve(game))
        self.assertEqual((0, 1), self._counters(game, pair))
        self._finish_combat(game)
        self.assertEqual((1, 1), self._counters(game, pair))
        self.assertEqual(38, game.state.players["B"].life)

    def test_attackpair_incarnation(self):
        game, _, pair = self._declare_pair()
        self.assertEqual(2, len(self._damage_stack(game)))
        blink, changed = pair
        original = blink.logical_object_id
        game.engine.move_card(blink.object_id, "exile", reason="blink")
        game.engine.move_card(blink.object_id, "battlefield", controller="A", reason="blink return")
        game.engine.change_control(changed.object_id, "D", reason="take control after damage")
        self.assertNotEqual(original, game.state.cards[blink.object_id].logical_object_id)
        self.assertIsNone(self.resolve(game))
        self.assertEqual((0, 1), self._counters(game, pair))

    def test_attackpair_replacement(self):
        from test_qualified_public_history import QualifiedPublicHistoryNativeTests

        game, sources, pair = self._declare_pair(extra="Doubling Season")
        QualifiedPublicHistoryNativeTests.until(
            self, game, lambda s: s.state.active_player == "B" and s.state.step == "upkeep",
        )
        self.assertEqual((2, 2), self._counters(game, pair))
        self.assertEqual((0,), self._counters(game, sources))
        self.assertFalse(any(row.active for row in game.state.delayed_triggers))
        self.replay(game, load=True)

    def test_attackpair_end(self):
        for ending in ("ordinary", "end_combat_now", "end_turn_now"):
            with self.subTest(ending=ending):
                game, _, pair = self._declare_pair()
                if ending == "ordinary":
                    self._finish_combat(game)
                else:
                    getattr(game.engine.turn_steps, ending)(actor="A", reason="abrupt ending")
                self.assertFalse(any(row.active for row in game.state.delayed_triggers))
                self.assertFalse(self._combat_hit(game, pair[0]))

    def test_attackpair_extra(self):
        for count in (1, 2):
            with self.subTest(count=count):
                game, sources, pair = self._declare_pair()
                game.engine.turn_steps.schedule_extra_combat("A", source=sources[0].ref)
                self.until(game, lambda s: s.state.step == "end_combat" and not s.state.stack)
                for attacker in pair:
                    game.state.cards[attacker.object_id].tapped = False
                self.attack(game, [(card, "B") for card in pair[:count]])
                self.assertTrue(all("first strike" in game.engine._combat_keywords(game.state.cards[card.object_id])
                                    for card in pair))
                self.assertFalse(any(row.active for row in game.state.delayed_triggers))
                self.assertIsNone(self.resolve(game))
                active = [row for row in game.state.delayed_triggers if row.active]
                self.assertEqual([] if count == 1 else [2, 2], [row.condition["combat_ordinal"] for row in active])
                self._finish_combat(game)
                self.assertEqual((1, 1) if count == 1 else (2, 2), self._counters(game, pair))

    def test_attackpair_history(self):
        from quorune.turn_history_model import TurnHistory

        game, _, pair = self._declare_pair()
        game = self.replay(game, load=True)
        original = game.state.turn_history
        self.assertEqual(1, original.combat_phases_begun)
        self.assertEqual(original.to_dict(), TurnHistory.from_dict(original.to_dict()).to_dict())
        for history_index, history in enumerate((None, TurnHistory(turn_sequence=game.state.turn_sequence), deepcopy(original))):
            if history and history.combat_phases_begun:
                history.turn_sequence += 1
            with self.subTest(history_index=history_index):
                game.state.turn_history = history
                with self.assertRaises(GameRuleError):
                    self._combat_hit(game, pair[0])
        game.state.turn_history = original
        self.assertEqual(1, len(self._combat_hit(game, pair[0])))

    def test_attackpair_forgery(self):
        from quorune.rules.attack_batches import ATTACK_PAIR_MEMBERS, resolving_attack_pair

        game, _, pair = self._declare_pair(resolve=False)
        item = deepcopy(game.state.stack[-1])
        item.context["currently_resolving"] = True
        original = item.context[ATTACK_PAIR_MEMBERS]
        self.assertEqual(2, len(resolving_attack_pair(game.engine, item, "A")))
        with self.assertRaises(ValueError):
            resolving_attack_pair(game.engine, item, "D")
        for members_index, members in enumerate(((original[0], original[0]), (original[0], ("other", "missing@1")))):
            with self.subTest(members_index=members_index), self.assertRaises(ValueError):
                item.context[ATTACK_PAIR_MEMBERS] = members
                resolving_attack_pair(game.engine, item, "A")
        item.context[ATTACK_PAIR_MEMBERS] = original
        self.assertIsNone(self.resolve(game))
        row = game.state.delayed_triggers[0]
        for changes in ({"declared_combat_counter": True}, {"combat_ordinal": False},
                        {"source_logical_object_id": "other@0"}):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                forged = deepcopy(row)
                forged.condition.update(changes)
                watches.validate_combat_counter_trigger(forged)
        stale = deepcopy(row)
        stale.expires_turn_sequence -= 1
        with self.assertRaises(ValueError):
            watches.validate_combat_counter_trigger(stale)
        delayed, = self._combat_hit(game, pair[0])
        delayed.context["dynamic_effects"][0]["amount"] = 2
        with self.assertRaises(ValueError):
            watches.validate_combat_counter_item(row, delayed)
        self.assertEqual((0, 0), self._counters(game, pair))

    def test_attackpair_rollback(self):
        from quorune import counter_placement, trigger_processing
        from quorune import continuous_effect_state

        for owner, name in ((continuous_effect_state, "create_resolution_continuous_effect_components"),
                            (trigger_processing, "schedule_delayed_trigger"),
                            (counter_placement, "commit_counter_placement_plan")):
            with self.subTest(stage=name):
                game, _, pair = self._declare_pair(resolve=False)
                if owner is counter_placement:
                    self.assertIsNone(self.resolve(game))
                    self._damage_stack(game)
                for _ in range(3):
                    result = game.act(game.pending_principals()[0], {"action_id": "pass"})
                    self.assertTrue(result.ok, result.summary)
                principal = game.pending_principals()[0]
                before = authoritative_state_hash(game.state)
                original = getattr(owner, name)

                def fail_after_write(*args, **kwargs):
                    original(*args, **kwargs)
                    raise GameRuleError("injected post-write failure")

                with patch.object(owner, name, side_effect=fail_after_write) as fault:
                    result = game.act(principal, {"action_id": "pass"})
                    self.assertFalse(result.ok, result.summary)
                    self.assertTrue(fault.called)
                self.assertEqual(before, authoritative_state_hash(game.state))
                result = game.act(principal, {"action_id": "pass"})
                self.assertTrue(result.ok, result.summary)
                self._finish_combat(game)
                self.assertEqual((1, 1), self._counters(game, pair))
