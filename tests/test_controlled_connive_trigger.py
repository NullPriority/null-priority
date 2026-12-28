"""Committed creature Connive triggers independently optional fixed mana."""
import json
import scenario_protocol_fixture as scenario
from runtime_assertion_support import assert_rejected_action_preserves_state_hash as reject
import tempfile
import unittest
from pathlib import Path
from fixture_db_support import assert_original_and_native_mutation_blocks
from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from scripts.build_test_database import build_fixture_database
from native_database_fixture import finish_bound_native_database

TEXT=('Flying\nWhenever Ultron attacks, he connives. (Draw a card, then discard a card. If you discarded a nonland card, '
      'put a +1/+1 counter on this creature.)\nWhenever a creature you control connives, you may pay {1}. '
      'If you do, create a 2/2 colorless Robot Villain artifact creature token.')

class ControlledConniveTriggerTests(InheritedNativeFixture,unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary=tempfile.TemporaryDirectory();folder=Path(cls.temporary.name)
        base=json.loads((ROOT/'tests/fixtures/bound-effect-program-cards.json').read_bytes())
        cards=[r for r in base['cards'] if r['name'] in {'Generic Bound Commander','Generic Bound Plains','Generic Bound Body'}]
        def row(i,name,kind,cost,cmc,text='',power=None,toughness=None):
            return {**base['cards'][0],'oracle_id':f'00000000-0000-4000-8000-{923800+i:012d}',
                'name':name,'type_line':kind,'mana_cost':cost,'cmc':cmc,'oracle_text':text,'power':power,
                'toughness':toughness,'colors':[],'color_identity':[],'keywords':[]}
        source=row(0,'Ultron, Unlimited','Legendary Artifact Creature — Robot Villain','{1}{U}{B}',3,TEXT,'2','2')
        source.update(oracle_id='436501ca-0998-43fc-975f-87c2d34caab3',colors=['B','U'],color_identity=['B','U'],keywords=['Flying','Connive'])
        cards.extend((source,row(1,'Connive Nonland','Instant','{1}',1,'You gain 1 life.'),))
        fixture=folder/'controlled-connive.json';fixture.write_text(json.dumps({**base,'cards':cards,'rulings':[]}),encoding='utf8')
        database=folder/'controlled-connive.sqlite3';build_fixture_database([fixture],database)
        finish_bound_native_database(cls, database, deck_name='Controlled Connive')

    def test_original_attacking_connive_and_controlled_payment_are_independent(self):
        assert_original_and_native_mutation_blocks(
            self,
            self.db.lookup("Ultron, Unlimited", fuzzy=False),
            "quorune.compiler.controlled_connive_trigger.native_controlled_creature_connive_payment",
            compile_fn=compile_oracle_card,
        )

    def test_own_attack_connive_and_separate_optional_payment_replay(self):
        for pay in (False,True):
            with self.subTest(pay=pay):
                game=self.session(923801+pay);source=self.add(game.engine,'Ultron, Unlimited');source.acquired_control_turn_count=-1
                card=self.add(game.engine,'Connive Nonland',zone='hand',ref='connive-private-discard')
                hidden=self.add(game.engine,'Generic Bound Body',seat='D',zone='hand',ref='connive-foreign-private')
                self.add(game.engine, 'Generic Bound Plains', ref='connive-payment-land')
                self.assert_closed(game,source);self.prepare(game);self.checkpoint(game)
                self.attack(game,[(source,'B')]);self.assertEqual('semantic.choice',self.resolve(game).kind)
                before=authoritative_state_hash(game.state)
                self.assertFalse(game.act('pilot:B',{'action_id':'choose','cards':[card.ref]}).ok)
                self.assertEqual(before,authoritative_state_hash(game.state));game=self.replay(game,load=True)
                result=game.act('pilot:A',{'action_id':'choose','cards':[card.ref]});self.assertTrue(result.ok,result.summary)
                self.assertEqual('semantic.choice',self.resolve(game).kind);game=self.replay(game,load=True)
                result=game.act('pilot:A',{'action_id':'choose','pay':pay});self.assertTrue(result.ok,result.summary)
                self.assertIsNone(self.resolve(game))
                robots=[c for c in game.state.cards.values() if c.is_token and c.zone=='battlefield' and c.controller=='A']
                self.assertEqual(int(pay),len(robots));self.assertEqual(1,game.state.cards[source.object_id].counters['+1/+1'])
                for principal in ('pilot:A','pilot:B','pilot:C','spectator'):
                    self.assertNotIn(hidden.ref,json.dumps(game.packet(principal,full=True)))
                self.replay(game,load=True)

    def _pinned_game(self, seed):
        from common import resolve_pinned_card_db
        from quorune.carddb import CardDatabase
        from quorune.deck import DeckDefinition, DeckEntry

        # The narrow Ultron fixture still owns the independent Robot controls.
        if "db" not in vars(self):
            self.db = CardDatabase(resolve_pinned_card_db())
            self.addCleanup(self.db.close)
            commander = "Isamaru, Hound of Konda"
            self.deck = DeckDefinition("Controlled connive", [
                DeckEntry(commander, 1, "commander"), DeckEntry("Plains", 30),
            ], [commander])
        return self.session(seed)

    def _villain_game(self, seed, *, cast_source=False):
        game = self._pinned_game(seed)
        source = self.add(game.engine, "Iron Monger, Sadistic Tycoon", zone="hand" if cast_source else "battlefield")
        self.assertEqual("7324d8c0-3a30-452b-b05d-ec7b6a98666c", source.oracle_id)
        self.assert_closed(game, source)
        return game, source

    @staticmethod
    def _counters(game, *cards):
        return tuple(game.state.cards[c.object_id].counters.get("+1/+1", 0) for c in cards)

    def _connive(self, game, discard, *, seat="A"):
        decision = self.resolve(game)
        self.assertEqual(("semantic.choice", [seat]), (decision.kind, decision.actors))
        offered = game.packet("pilot:" + seat, full=True)["decision"]["legal_actions"][0]["choice_schema"]
        self.assertIn(discard.ref, offered["legal_refs"])
        for viewer in ("pilot:A", "pilot:B", "pilot:C", "pilot:D", "spectator"):
            if viewer != "pilot:" + seat:
                self.assertNotIn(discard.ref, json.dumps(game.packet(viewer, full=True)))
        command = {"action_id": "choose", "cards": [discard.ref]}
        reject(self, game, "pilot:D", command)
        for refs in ([], [discard.ref, discard.ref], ["stale-ref"]):
            reject(self, game, "pilot:" + seat, {**command, "cards": refs})
        resumed = self.replay(game, load=True)
        scenario.accepted_action(self, resumed.act, "pilot:" + seat, command)
        self.assertEqual("graveyard", resumed.state.cards[discard.object_id].zone)
        return resumed

    def test_planthreshold_source(self):
        from dataclasses import replace

        game = self._pinned_game(720001)
        source = self.add(game.engine, "Glorious Purpose")
        self.assert_closed(game, source)
        record = self.db.lookup("Glorious Purpose", fuzzy=False)
        self.assertEqual(("182baad0-ec6e-4e93-9dfc-7c80b37005de", "{1}{U}", "Enchantment — Plan", "normal"),
                         (record.oracle_id, record.mana_cost, record.type_line, record.layout))
        self.assertFalse(self.db.rulings(record))
        expected = [
            "Whenever a creature you control connives, put a +1/+1 counter on that creature and a plan counter "
            "on this enchantment.",
            "When the sixth plan counter is put on this enchantment, sacrifice it. If you do, exile the top four "
            "cards of your library. You may cast any number of spells from among them without paying their mana "
            "costs. Put the rest into your hand.",
        ]
        self.assertEqual(expected, record.oracle_text.splitlines())
        ir = compile_oracle_card(record, capability_registry=self.registry, capability_profile="commander_review")
        self.assertEqual("exact", ir.status, ir.material_residuals)
        nodes = ir.faces[0].nodes
        self.assertEqual(expected, [record.oracle_text[n.span.start:n.span.end] for n in nodes])
        self.assertEqual(["permanent.connives", "counter.committed_transition.v1"], [n.event for n in nodes])
        for old, new in (("that creature", "another creature"), ("sixth", "seventh"),
                         ("four cards", "five cards"), ("your hand", "your graveyard")):
            with self.subTest(changed=old):
                edited = replace(record, oracle_text=record.oracle_text.replace(old, new))
                changed = compile_oracle_card(edited, capability_registry=self.registry,
                                              capability_profile="commander_review")
                self.assertNotEqual("exact", changed.status)

    def test_planthreshold_actual_completion(self):
        for index, removed in enumerate((None, "source", "creature")):
            with self.subTest(removed=removed):
                game = self._pinned_game(720010 + index)
                source = self.add(game.engine, "Glorious Purpose", zone="hand")
                sentry = self.add(game.engine, "Scurrilous Sentry", zone="hand")
                discard = self.add(game.engine, "Forest", zone="hand", ref="connive-land")
                if removed:
                    answer = self.add(game.engine, "Disenchant" if removed == "source" else "Unsummon",
                                      zone="hand", seat="B")
                    game.state.players["B"].mana_pool.update({"C": 1, "U": 1, "W": 1})
                scenario.prepare_checkpoint(self, game, source, sentry, mana={"C": 4, "B": 1, "U": 1})
                self.cast_for(game, "A", source, reserve={"C": 3, "B": 1})
                self.resolve_top(game)
                self.cast(game, "A", sentry)
                game = self._connive(game, discard)
                trigger, = game.state.stack
                self.assertEqual((source.object_id, sentry.object_id, "permanent.connives"),
                                 (trigger.source_object_id, trigger.context["conniver_object_id"], trigger.context["event"]))
                self.assertFalse(trigger.targets)
                if removed:
                    recipient = source if removed == "source" else sentry
                    self.cast(game, "B", answer, [recipient.ref])
                    self.resolve_top(game)
                self.assertIsNone(self.resolve(game))
                self.assertEqual((int(removed != "creature"),), self._counters(game, sentry))
                self.assertEqual(int(removed != "source"), game.state.cards[source.object_id].counters.get("plan", 0))
                self.replay(game, load=True)

    def _plan_crossing(self, seed, start, amount, *, answer=False, pool=None, battlefield=(), prohibited=False):
        from quorune.counter_placement import CounterPlacementRequest, place_counters

        game = self._pinned_game(seed)
        source = self.add(game.engine, "Glorious Purpose")
        if start:
            source.counters["plan"] = start
        if answer:
            self.add(game.engine, "Disenchant", zone="hand", seat="B", ref="answer")
            game.state.players["B"].mana_pool.update({"C": 1, "W": 1})
        for name in battlefield:
            self.add(game.engine, name)
        if prohibited:
            from quorune.continuous_effect_model import ContinuousObjectIdentity
            from quorune.continuous_effect_state import commit_continuous_effect
            from quorune.sacrifice_prohibition_model import ResolvedSacrificeProhibition

            commit_continuous_effect(game.state, ResolvedSacrificeProhibition(
                "no-plan-sacrifice", game.engine._next_zone_timestamp(),
                ContinuousObjectIdentity(source.object_id, source.logical_object_id),
            ))
        if pool is None:
            pool = ("Island", "Forest", "Grizzly Bears", "Memnite")
        cards = [self.add(game.engine, name, zone="library", ref=f"subset-{i}") for i, name in enumerate(pool)]
        for card in cards:
            card.known_to.clear()
            card.revealed_to.clear()
        place_counters(game.engine, (CounterPlacementRequest("permanent", source.object_id, "plan", amount, "C"),),
                       reason="external placement")
        scenario.prepare_checkpoint(self, game, source)
        return game, source, cards

    def test_planthreshold_sixth_and_sacrifice(self):
        for index, (start, amount, count) in enumerate(((0, 5, 0), (5, 1, 1), (4, 4, 1), (6, 1, 0))):
            with self.subTest(start=start, amount=amount):
                game, source, cards = self._plan_crossing(720020 + index, start, amount, answer=True)
                self.assertEqual(count, len(game.state.stack))
                if count:
                    trigger, = game.state.stack
                    self.assertEqual((start, start + amount), (trigger.context["before"], trigger.context["after"]))
                    self.cast(game, "B", game.state.cards["fixture:answer"], [source.ref])
                    self.resolve_top(game)
                    self.assertIsNone(self.resolve(game))
                    self.assertEqual("graveyard", game.state.cards[source.object_id].zone)
                self.assertTrue(all(game.state.cards[c.object_id].zone == "library" for c in cards))
                self.replay(game, load=True)

    def test_planthreshold_dependency_withdrawal(self):
        from dataclasses import replace
        from quorune.card_programs.binding import bind_semantic_program_runtime

        game = self._pinned_game(720040)
        source = self.add(game.engine, "Glorious Purpose")
        abilities = game.engine.semantics.programs_for_oracle(source.oracle_id)
        self.assertEqual(2, len(abilities))
        for program in abilities:
            profile = "commander_review"
            binding = bind_semantic_program_runtime(program, capability_registry=self.registry, profile=profile)
            self.assertTrue(binding["strict"], binding)
            for cap in program.capability_dependencies:
                with self.subTest(event=program.event, withdrawn=cap):
                    reduced = tuple(key for key in program.capability_dependencies if key != cap)
                    mutated = replace(program, capability_dependencies=reduced,
                                      capability_closure=self.registry.closure(reduced, profile=profile).to_dict())
                    denied = bind_semantic_program_runtime(mutated, capability_registry=self.registry, profile=profile)
                    self.assertFalse(denied["strict"], denied)
            if program.event == "permanent.connives":
                mutations = (list(reversed(program.effects)), list(program.effects[:1]),
                             [{**program.effects[0], "amount": True}, program.effects[1]])
            else:
                mutations = tuple([{**program.effects[0], "fixed_source_sacrifice_version": v}] for v in (1, 7, 8.0))
            for effects in mutations:
                denied = bind_semantic_program_runtime(replace(program, effects=effects),
                                                       capability_registry=self.registry, profile=profile)
                self.assertFalse(denied["strict"], denied)

    def test_planthreshold_rollback(self):
        from unittest.mock import patch
        from quorune import discover_casting
        from quorune.errors import GameRuleError

        game, source, cards = self._plan_crossing(720041, 5, 1)
        original = discover_casting.bind_sacrificed_subset

        def fail_after_payment(*args):
            original(*args)
            self.assertEqual("graveyard", game.state.cards[source.object_id].zone)
            raise GameRuleError("Injected failure after sacrifice")

        with patch.object(discover_casting, "bind_sacrificed_subset", side_effect=fail_after_payment) as probe:
            for _ in range(4):
                actor = game.pending_principals()[0]
                before = authoritative_state_hash(game.state)
                result = game.act(actor, {"action_id": "pass"})
                if not result.ok:
                    self.assertIn("Injected failure after sacrifice", result.summary)
                    break
            probe.assert_called_once()
        self.assertEqual(before, authoritative_state_hash(game.state))
        self.assertEqual("battlefield", game.state.cards[source.object_id].zone)
        self.assertTrue(all(game.state.cards[c.object_id].zone == "library" for c in cards))
        restored = self.replay(game, load=True)
        for trial in (game, restored):
            scenario.accepted_action(self, trial.act, actor, {"action_id": "pass"})
            self.assertEqual("semantic.choice", trial.state.pending_decision.kind)
        self.assertEqual(authoritative_state_hash(game.state), authoritative_state_hash(restored.state))

    def test_planthreshold_counter_or_cancel(self):
        for index, mode in enumerate(("counter", "blink", "stolen", "short", "empty")):
            with self.subTest(mode=mode):
                game, source, cards = self._plan_crossing(720050 + index, 4, 3)
                library = game.state.players["A"].zones["library"]
                if mode == "counter":
                    game.engine._counter_stack_item(game.state.stack[-1].ref)
                elif mode == "blink":
                    game.engine.move_card(source.object_id, "exile")
                    game.engine.move_card(source.object_id, "battlefield")
                elif mode == "stolen":
                    game.engine.change_control(source.object_id, "B", reason="change controller")
                else:
                    for oid in list(library)[2 if mode == "short" else 0:]:
                        game.engine.move_card(oid, "exile", reason="short library")
                before = list(library)
                self.assertIsNone(self.resolve(game))
                if mode in {"short", "empty"}:
                    self.assertEqual("graveyard", game.state.cards[source.object_id].zone)
                    self.assertFalse(library)
                    self.assertTrue(all(game.state.cards[oid].zone == "hand" for oid in before))
                    self.assertTrue(all(game.state.cards[c.object_id].zone == "exile" for c in cards))
                else:
                    self.assertEqual("battlefield", game.state.cards[source.object_id].zone)
                    self.assertEqual(before, library)

    def test_planthreshold_positive_resolution(self):
        for count in (0, 1, 2):
            with self.subTest(casts=count):
                game, source, cards = self._plan_crossing(720030 + count, 5, 1)
                before = list(game.state.players["A"].zones["library"])
                draws = sum(e.code == "card.draw" for e in game.state.events)
                self.assertEqual("semantic.choice", self.resolve(game).kind)
                self.assertEqual("graveyard", game.state.cards[source.object_id].zone)
                self.assertEqual(before[:-4], game.state.players["A"].zones["library"])
                self.assertTrue(all(game.state.cards[c.object_id].zone == "exile" for c in cards))
                for index, card in enumerate(cards[2:]):
                    game = self.replay(game, load=True)
                    self.assertEqual(["pilot:A"], game.pending_principals())
                    ctx = game.packet("pilot:A", full=True)["decision"]["ctx"]
                    options = ctx.get("cast_options") or ctx["context"]["cast_options"]
                    self.assertEqual({c.ref for c in cards[2 + index:]}, {option["card"] for option in options})
                    chosen = next(o for o in options if o["card"] == card.ref)
                    cast = {"action_id": "choose", "choice": "cast",
                            "cast": {"card": card.ref, "cost_option": chosen["id"]}}
                    reject(self, game, "pilot:B", cast)
                    reject(self, game, "pilot:A", {**cast, "cast": {"card": cards[0].ref, "cost_option": chosen["id"]}})
                    if count == index:
                        scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "choose", "choice": "decline"})
                        break
                    scenario.accepted_action(self, game.act, "pilot:A", cast)
                    reject(self, game, "pilot:A", cast)
                self.assertEqual([c.object_id for c in cards[2:2 + count]], [s.card_object_id for s in game.state.stack])
                for i, card in enumerate(cards):
                    self.assertEqual("stack" if 2 <= i < 2 + count else "hand", game.state.cards[card.object_id].zone)
                self.assertEqual(draws, sum(e.code == "card.draw" for e in game.state.events))
                self.assertIsNone(self.resolve(game))
                self.replay(game, load=True)

    def _plan_options(self, game):
        self.assertEqual("semantic.choice", game.state.pending_decision.kind)
        self.assertEqual(["pilot:A"], game.pending_principals())
        ctx = game.packet("pilot:A", full=True)["decision"]["ctx"]
        return ctx.get("cast_options") or ctx["context"]["cast_options"]

    def _plan_command(self, game, card, **fields):
        options = self._plan_options(game)
        option, = [row for row in options if row["card"] == card.ref
                   and ("face" not in fields or row.get("face") == fields["face"])]
        return {"action_id": "choose", "choice": "cast", "cast": {
            "card": card.ref, "cost_option": option["id"], **fields,
        }}

    def test_planthreshold_six_paid_connives_through_remainder(self):
        from quorune.impulse_access import current_temporary_play_permission

        game = self._pinned_game(720070)
        source = self.add(game.engine, "Glorious Purpose", zone="hand")
        sentries = [self.add(game.engine, "Scurrilous Sentry", zone="hand", ref=f"conniver-{i}") for i in range(6)]
        hidden = self.add(game.engine, "Forest", zone="library", ref="unreached-library-card")
        pool = [self.add(game.engine, name, zone="library", ref=f"reward-{i}") for i, name in enumerate(
            ("Island", "Lightning Bolt", "Hill Giant", "Grizzly Bears"))]
        draws = [self.add(game.engine, "Plains", zone="library", ref=f"private-draw-{i}") for i in range(6)]
        for card in (hidden, *pool, *draws):
            card.known_to.clear()
            card.revealed_to.clear()
        scenario.prepare_checkpoint(self, game, source, sentries[0], mana={"C": 19, "B": 6, "U": 1})
        self.cast_for(game, "A", source, reserve={"C": 18, "B": 6})
        self.resolve_top(game)
        original = game.state.cards[source.object_id].logical_object_id
        for n, (sentry, discard) in enumerate(zip(sentries, reversed(draws)), start=1):
            left = 6 - n
            self.cast_for(game, "A", sentry, reserve={"C": 3 * left, "B": left} if left else {})
            game = self._connive(game, discard)
            trigger, = game.state.stack
            self.assertEqual(("permanent.connives", source.object_id, sentry.object_id),
                             (trigger.context["event"], trigger.source_object_id, trigger.context["conniver_object_id"]))
            self.assertEqual(n - 1, game.state.cards[source.object_id].counters.get("plan", 0))
            self.assertEqual((0,), self._counters(game, sentry))
            self.resolve_top(game)
            self.assertEqual((1,), self._counters(game, sentry))
            self.assertEqual(n, game.state.cards[source.object_id].counters["plan"])
            self.assertEqual(int(n == 6), len(game.state.stack))
        self.assertFalse(any(game.state.players["A"].mana_pool.values()))
        self.assertEqual(6, sum(e.code == "connive.complete" for e in game.state.events))
        crossing, = game.state.stack
        self.assertEqual(("counter.committed_transition.v1", original, "plan", 5, 6), tuple(
            crossing.context[k] for k in ("event", "card_object_identity", "counter", "before", "after")))
        game = self.replay(game, load=True)
        for viewer in ("pilot:A", "pilot:B", "pilot:C", "pilot:D", "spectator"):
            packet = json.dumps(game.packet(viewer, full=True))
            for card in (hidden, *pool):
                self.assertNotIn(card.ref, packet)
        draw_count = sum(e.code == "card.draw" for e in game.state.events)
        self.assertEqual("semantic.choice", self.resolve(game).kind)
        self.assertEqual("graveyard", game.state.cards[source.object_id].zone)
        self.assertTrue(all(game.state.cards[c.object_id].zone == "exile" for c in pool))
        land, bolt, giant, bears = pool
        chosen = (bears, bolt, giant)
        for i, card in enumerate(chosen):
            self.assertEqual({c.ref for c in chosen[i:]}, {r["card"] for r in self._plan_options(game)})
            self.assertIn(crossing.ref, [item.ref for item in game.state.stack])
            command = self._plan_command(game, card, **({"targets": ["B"]} if card is bolt else {}))
            if card is bolt:
                reject(self, game, "pilot:A", {**command, "cast": {**command["cast"], "targets": [land.ref]}})
            reject(self, game, "pilot:D", command)
            scenario.accepted_action(self, game.act, "pilot:A", command)
            reject(self, game, "pilot:A", command)
            if i == 1:
                game = self.replay(game, load=True)
        self.assertEqual([c.object_id for c in chosen], [item.card_object_id for item in game.state.stack])
        self.assertEqual("hand", game.state.cards[land.object_id].zone)
        self.assertEqual(hidden.object_id, game.state.players["A"].zones["library"][-1])
        self.assertEqual(draw_count, sum(e.code == "card.draw" for e in game.state.events))
        self.assertEqual(40, game.state.players["B"].life)
        for viewer in ("pilot:B", "pilot:C", "pilot:D", "spectator"):
            packet = game.packet(viewer, full=True)
            self.assertNotIn("hand", packet["state"]["players"]["A"])
            self.assertNotIn(hidden.ref, json.dumps(packet))
        for card in pool:
            self.assertIsNone(current_temporary_play_permission(game.state, "A", game.state.cards[card.object_id]))
        self.assertIsNone(self.resolve(game))
        self.assertEqual(37, game.state.players["B"].life)
        self.assertEqual(["hand", "graveyard", "battlefield", "battlefield"],
                         [game.state.cards[c.object_id].zone for c in pool])
        self.replay(game, load=True)

    def test_planthreshold_four_cast_prices_faces_and_targets(self):
        game, _, cards = self._plan_crossing(
            720071, 5, 1, pool=("Blaze", "Wear // Tear", "Village Rites", "Stone Golem"),
            battlefield=("Grizzly Bears", "Sol Ring", "Fervor"),
        )
        blaze, split, rites, golem = cards
        self.assertEqual("semantic.choice", self.resolve(game).kind)
        options = self._plan_options(game)
        self.assertEqual({"Wear", "Tear"}, {r["face"] for r in options if r["card"] == split.ref})
        command = self._plan_command(game, split, face="Wear", targets=["sol-ring"])
        reject(self, game, "pilot:A", {**command, "cast": {**command["cast"], "face": "Tear"}})
        scenario.accepted_action(self, game.act, "pilot:A", command)
        command = self._plan_command(game, blaze, targets=["C"], x=0)
        for extra in ({"x": 1}, {"x": False}, {"from": "hand"}, {"cost_option": "normal"},
                      {"payment": {"R": 1}}, {"auto_pay": False}, {"alternative_cost": "free"}):
            reject(self, game, "pilot:A", {**command, "cast": {**command["cast"], **extra}})
        scenario.accepted_action(self, game.act, "pilot:A", command)
        self.assertEqual(0, next(s for s in game.state.stack if s.card_object_id == blaze.object_id).x_value)
        game = self.replay(game, load=True)
        command = self._plan_command(game, rites, sacrifice_cards=["grizzly-bears"])
        for refs in ([], [golem.ref], ["sol-ring"]):
            reject(self, game, "pilot:A", {**command, "cast": {**command["cast"], "sacrifice_cards": refs}})
        scenario.accepted_action(self, game.act, "pilot:A", command)
        self.assertEqual("graveyard", game.state.cards["fixture:grizzly-bears"].zone)
        scenario.accepted_action(self, game.act, "pilot:A", self._plan_command(game, golem))
        self.assertEqual([c.object_id for c in (split, blaze, rites, golem)], [s.card_object_id for s in game.state.stack])
        self.assertIsNone(self.resolve(game))
        self.assertEqual("graveyard", game.state.cards["fixture:sol-ring"].zone)
        self.assertEqual("battlefield", game.state.cards["fixture:fervor"].zone)
        self.assertEqual(40, game.state.players["C"].life)
        self.replay(game, load=True)

    def test_planthreshold_payments_and_diverted_arrivals(self):
        from unittest.mock import patch
        from quorune.replacement_effects import ReplacementClass, ReplacementEffect
        from quorune.semantic_runtime import zone_replacements

        game, source, cards = self._plan_crossing(720072, 5, 1, prohibited=True)
        self.assertIsNone(self.resolve(game))
        self.assertEqual("battlefield", game.state.cards[source.object_id].zone)
        self.assertTrue(all(game.state.cards[c.object_id].zone == "library" for c in cards))
        self.replay(game, load=True)

        game, source, cards = self._plan_crossing(720073, 5, 1, battlefield=("Rest in Peace",))
        self.assertEqual("semantic.choice", self.resolve(game).kind)
        self.assertEqual("exile", game.state.cards[source.object_id].zone)
        self.assertEqual({c.ref for c in cards[2:]}, {r["card"] for r in self._plan_options(game)})
        scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "choose", "choice": "decline"})
        self.assertTrue(all(game.state.cards[c.object_id].zone == "hand" for c in cards))
        self.assertEqual("exile", game.state.cards[source.object_id].zone)
        self.replay(game, load=True)

        game, _, cards = self._plan_crossing(720074, 5, 1)
        diverted, survivor = cards[2:]
        collect = zone_replacements.collect_zone_change_replacement_effects
        redirect = ReplacementEffect(
            "test:redirect-plan-library", "test:destination", "zone.change", ReplacementClass.OTHER,
            conditions={"origin": {"eq": "library"}, "destination": {"eq": "exile"},
                        "object_ref": {"eq": diverted.ref}},
            operations=({"op": "set", "field": "destination", "value": "graveyard"},),
        )
        with patch.object(zone_replacements, "collect_zone_change_replacement_effects",
                          side_effect=lambda host, **kw: (*collect(host, **kw), redirect)):
            self.assertEqual("semantic.choice", self.resolve(game).kind)
            self.assertEqual("graveyard", game.state.cards[diverted.object_id].zone)
            self.assertEqual([survivor.ref], [row["card"] for row in self._plan_options(game)])
            command = self._plan_command(game, survivor)
            reject(self, game, "pilot:A", {**command, "cast": {**command["cast"], "card": diverted.ref}})
            game = self.replay(game, load=True)
            scenario.accepted_action(self, game.act, "pilot:A", command)
            self.assertEqual(["hand", "hand", "graveyard", "stack"], [game.state.cards[c.object_id].zone for c in cards])
            self.assertIsNone(self.resolve(game))
            self.replay(game, load=True)

    def test_planthreshold_recross_and_independent_payments(self):
        from common import change_permanent_counter
        from quorune.counter_placement import CounterPlacementRequest, place_counters

        game, source, cards = self._plan_crossing(720075, 5, 1)
        original, = game.state.stack
        self.assertEqual((6, 4), change_permanent_counter(game.engine, source, "plan", -2))
        place_counters(game.engine, (CounterPlacementRequest("permanent", source.object_id, "plan", 3, "B"),),
                       reason="another counter placement")
        scenario.prepare_checkpoint(self, game)
        old, new = game.state.stack
        self.assertEqual(original.ref, old.ref)
        self.assertNotEqual(old.context["event_id"], new.context["event_id"])
        self.assertEqual((4, 7), (new.context["before"], new.context["after"]))
        library_size = len(game.state.players["A"].zones["library"])
        self.assertEqual("semantic.choice", self.resolve(game).kind)
        scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "choose", "choice": "decline"})
        self.assertEqual([old.ref], [s.ref for s in game.state.stack])
        self.assertIsNone(self.resolve(game))
        self.assertEqual(library_size - 4, len(game.state.players["A"].zones["library"]))
        self.assertTrue(all(game.state.cards[c.object_id].zone == "hand" for c in cards))
        self.replay(game, load=True)

    def test_planthreshold_independent_registered_authorities(self):
        from copy import deepcopy
        from capability_evidence_support import build_verified_capability_registry
        from quorune.card_programs.validation import rulings_source_hash
        from quorune.rules.capabilities import read_capability_registry_document
        from quorune.rules.evidence_storage import read_evidence_document
        from scripts.update_capability_evidence import discover_tests
        from test_controller_creature_keyword_absence import register_card

        self._pinned_game(720076)
        card = self.db.by_oracle_id("182baad0-ec6e-4e93-9dfc-7c80b37005de")
        report, registry = register_card(self.db, self.registry, card.name)
        self.assertTrue(report["strict_capability_ready"], report["blockers"])
        expected = (
            {"trigger.connive.plan_counter_and_sixth_sacrifice_exile_four_free_cast", "hand.connive.fixed_count",
             "counter.producer.fixed_effect", "counter.producer.fixed_event_object", "counter.producer.fixed_event_trigger",
             "counter.placement.quantity_replacement", "resolution.effect_sequence.fixed_clauses",
             "trigger.placement.apnap", "trigger.effect.fixed_event"},
            {"permanent.sacrifice.fixed_source", "zone.self_move.activated", "zone.exile.fixed_top_resolving_cast",
             "trigger.event.committed_counter_placement_transition", "casting.permission.one_shot_exile_without_mana",
             "zone.change.destination_replacement", "trigger.placement.apnap", "trigger.effect.fixed_event"},
        )
        programs = {p.ability_id: p for p in registry.programs_for_oracle(card.oracle_id)}
        self.assertEqual({"trigger:front:n1", "trigger:front:n2"}, set(programs))
        for i, required in enumerate(expected, start=1):
            program = programs[f"trigger:front:n{i}"]
            self.assertEqual(required, set(program.capability_dependencies))
            self.assertEqual(rulings_source_hash(self.db, card), program.provenance["source_rulings_hash"])
        raw = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
        declared = read_evidence_document(ROOT / "platform/capability-evidence-declarations.json")
        known = set(discover_tests(ROOT).values())
        for cap in sorted(set.union(*expected)):
            with self.subTest(withdrawn=cap):
                doc = deepcopy(raw)
                entry = next(r for r in doc["capabilities"] if r["id"] == cap)
                self.assertEqual("trusted", entry["status"])
                entry.update(status="blocked", blockers=["Glorious Purpose dependency withheld"],
                             dependency_fail_closed_status="not_run")
                withheld = build_verified_capability_registry(
                    doc, declaration_source=declared, discovered_test_ids=known,
                )
                ir = compile_oracle_card(card, capability_registry=withheld, capability_profile="commander_review")
                blockers = {b for r in ir.material_residuals for b in r.blockers}
                self.assertIn("capability:status:" + cap + ":blocked", blockers)
                self.assertFalse(any("unverified" in b for b in blockers))
                if cap in {"trigger.connive.plan_counter_and_sixth_sacrifice_exile_four_free_cast",
                           "counter.producer.fixed_event_object"}:
                    self.assertEqual([False, True], [n.exact for n in ir.faces[0].nodes])
                if cap in {"permanent.sacrifice.fixed_source", "zone.exile.fixed_top_resolving_cast",
                           "casting.permission.one_shot_exile_without_mana"}:
                    self.assertEqual([True, False], [n.exact for n in ir.faces[0].nodes])
                denied, _ = register_card(self.db, withheld, card.name)
                self.assertFalse(denied["strict_capability_ready"])
                control, _ = register_card(self.db, withheld, "Grizzly Bears")
                self.assertTrue(control["strict_capability_ready"], control["blockers"])

    def test_planthreshold_omitted_hand_move_is_detected(self):
        from unittest.mock import patch
        from quorune.semantic_choices import fixed_top_exile as owner

        game, source, cards = self._plan_crossing(720077, 5, 1)
        self.assertEqual("semantic.choice", self.resolve(game).kind)
        selected = cards[-1]
        scenario.accepted_action(self, game.act, "pilot:A", self._plan_command(game, selected))
        altered = self.replay(game, load=True)
        restored = self.replay(game, load=True)

        def finish(trial):
            draws = sum(e.code == "card.draw" for e in trial.state.events)
            scenario.accepted_action(self, trial.act, "pilot:A", {"action_id": "choose", "choice": "decline"})
            self.assertEqual([selected.object_id], [s.card_object_id for s in trial.state.stack])
            self.assertEqual("graveyard", trial.state.cards[source.object_id].zone)
            self.assertEqual(draws, sum(e.code == "card.draw" for e in trial.state.events))
            return tuple(trial.state.cards[c.object_id].zone for c in cards[:-1])

        self.assertEqual(("hand",) * 3, finish(game))
        with patch.object(owner, "_uncast_remainder", return_value=()) as omitted:
            self.assertEqual(("exile",) * 3, finish(altered))
            omitted.assert_called_once()
            self.assertEqual({c.object_id for c in cards[:-1]},
                             {identity.object_id for _, identity in omitted.call_args.args[1]})
        self.assertEqual(("hand",) * 3, finish(restored))
        self.assertEqual(authoritative_state_hash(game.state), authoritative_state_hash(restored.state))
        self.replay(restored, load=True)

    def test_planthreshold_exile_incarnation_and_group_integrity(self):
        from quorune.errors import GameRuleError
        from quorune.fixed_top_exile import fixed_top_exile_result_rows, free_subset_to_hand
        from quorune.rules.library_selection import LibrarySelectionObjectIdentity
        from quorune.semantic_choices.fixed_top_exile import _offer, _uncast_remainder

        game, _, cards = self._plan_crossing(720078, 5, 1)
        self.assertEqual("semantic.choice", self.resolve(game).kind)
        stack = game.state.stack[-1]

        def row(card):
            live = game.state.cards[card.object_id]
            identity = LibrarySelectionObjectIdentity(live.object_id, live.logical_object_id, live.ref)
            return {"owner": live.owner, "identity": identity.to_dict()}

        def snapshot(offer):
            return game.engine._semantic_choice_query("A", effect=offer, stack_item=stack)

        instruction = free_subset_to_hand("A")
        originals = [row(c) for c in reversed(cards)]
        offer = _offer(instruction, originals)
        initial = snapshot(offer)
        self.assertEqual({c.ref for c in cards[2:]}, {r["card"] for r in initial.authorized_cast_options()})
        moved = cards[2]
        game.engine.move_card(moved.object_id, "graveyard")
        game.engine.move_card(moved.object_id, "exile")
        self.assertNotEqual(originals[1], row(moved))
        current = snapshot(offer)
        self.assertEqual([cards[3].ref], [r["card"] for r in current.authorized_cast_options()])
        remainder, = _uncast_remainder(offer, fixed_top_exile_result_rows(offer), current)
        self.assertEqual((cards[3].ref, cards[1].ref, cards[0].ref), remainder.object_refs)
        forged = _offer(instruction, [originals[0], row(moved), *originals[2:]])
        before_hash = authoritative_state_hash(game.state)
        with self.assertRaisesRegex(GameRuleError, "linked exile group"):
            snapshot(forged)
        self.assertEqual(before_hash, authoritative_state_hash(game.state))

    def test_planthreshold_omitted_conniver_is_detected(self):
        from unittest.mock import patch
        from quorune import event_counter_reference as owner

        game = self._pinned_game(720079)
        source = self.add(game.engine, "Glorious Purpose")
        sentry = self.add(game.engine, "Scurrilous Sentry", zone="hand")
        land = self.add(game.engine, "Island", zone="hand", ref="private-plan-land")
        scenario.prepare_checkpoint(self, game, source, sentry, mana={"C": 3, "B": 1})
        self.cast(game, "A", sentry)
        game = self._connive(game, land)
        altered = self.replay(game, load=True)
        restored = self.replay(game, load=True)

        def placements(trial):
            self.assertIsNone(self.resolve(trial))
            self.assertEqual("graveyard", trial.state.cards[land.object_id].zone)
            self.assertEqual(1, trial.state.cards[source.object_id].counters["plan"])
            return self._counters(trial, sentry)

        self.assertEqual((1,), placements(game))
        with patch.object(owner, "resolve_event_counter_recipient", return_value=None) as omitted:
            self.assertEqual((0,), placements(altered))
            self.assertTrue(omitted.called)
            self.assertEqual(sentry.object_id, omitted.call_args.args[1].context["conniver_object_id"])
        self.assertEqual((1,), placements(restored))
        self.assertEqual(authoritative_state_hash(game.state), authoritative_state_hash(restored.state))
        self.replay(restored, load=True)

    def _pending_villain_counters(self, game, source, subject):
        trigger, = game.state.stack
        self.assertEqual(("triggered_ability", source.object_id, "A", "permanent.connives"),
                         (trigger.kind, trigger.source_object_id, trigger.controller, trigger.context["event"]))
        self.assertEqual(subject.object_id, trigger.context["conniver_object_id"])
        self.assertTrue(trigger.context["conniver_is_creature"])
        self.assertFalse(trigger.targets)
        reject(self, game, "pilot:A", {"action_id": "choose", "pay": True})

    def _villain_flying(self):
        game, source = self._villain_game(7015060)
        source.acquired_control_turn_count = -1
        ground = self.add(game.engine, "Grizzly Bears", seat="B")
        reach = self.add(game.engine, "Giant Spider", seat="B")
        scenario.prepare_checkpoint(self, game)
        self.assertIn("flying", game.engine._combat_keywords(source))
        self.attack(game, [(source, "B")])
        self.until(game, lambda s: s.state.pending_decision.kind == "combat.blockers")
        reject(self, game, "pilot:B", {"action_id": "block", "blocks": {ground.ref: source.ref}})
        scenario.accepted_action(self, game.act, "pilot:B", {"action_id": "block", "blocks": {reach.ref: source.ref}})
        self.until(game, lambda s: s.state.phase == "postcombat_main")
        self.assertEqual("graveyard", game.state.cards[source.object_id].zone)
        self.assertEqual(2, game.state.cards[reach.object_id].marked_damage)
        self.replay(game, load=True)

    def test_villain_set_after_connive(self):
        from quorune.card_programs import bind_card_program_runtime
        from quorune.card_programs.adapters import compile_best_available_card_program
        from quorune.deck import DeckDefinition, DeckEntry
        from quorune.preflight import semantic_preflight

        game, source = self._villain_game(7015061, cast_source=True)
        record = self.db.by_oracle_id(source.oracle_id)
        self.assertEqual(("{2}{B}", "Legendary Artifact Creature — Human Villain", "2", "2"),
                         (record.mana_cost, record.type_line, record.power, record.toughness))
        lines = ["Flying", "Whenever a creature you control connives, put a +1/+1 counter on each Villain you control."]
        self.assertEqual(lines, record.oracle_text.splitlines())
        self.assertEqual("legal", record.legalities["commander"])
        self.assertFalse(self.db.rulings(record))
        row, = semantic_preflight(self.db, DeckDefinition("Villains", [DeckEntry(record.name)], []))["cards"]
        self.assertEqual("fully_playable", row["status"], row)
        self.assertTrue(row["card_program_strict_capability_ready"])
        ir = compile_oracle_card(record, capability_registry=self.registry, capability_profile="commander_review")
        self.assertEqual("exact", ir.status, ir.material_residuals)
        nodes = ir.faces[0].nodes
        self.assertEqual(lines, [record.oracle_text[n.span.start:n.span.end] for n in nodes])
        self.assertEqual(["printed-keyword-list-v1", "controlled-creature-connive-counter-each-villain-v1"],
                         [n.template_id for n in nodes])
        program = compile_best_available_card_program(
            self.db, record, semantic_registry=game.engine.semantics,
            capability_registry=self.registry, capability_profile="commander_review",
        )
        bound = bind_card_program_runtime(program, capability_registry=self.registry, profile="commander_review")
        self.assertTrue(bound["strict_capability_ready"], bound)
        self.assertEqual({"static:front:n1", "trigger:front:n2"}, {x.ability_id for x in program.abilities})
        self.assertEqual({x.key for x in program.abilities},
                         {x.key for x in game.engine.semantics.programs_for_oracle(source.oracle_id)})
        trigger, = [p for p in program.abilities if p.event == "permanent.connives"]
        self.assertIsNone(trigger.target_schema)
        self.assertEqual({"all": [{"field": "controller", "op": "eq", "value": "$source.controller"},
                                  {"field": "conniver_is_creature", "op": "eq", "value": True}]},
                         trigger.event_condition)
        effect, = trigger.effects
        self.assertEqual(("place_counters_on_set", "+1/+1", 1, "$source"),
                         (effect["op"], effect["counter"], effect["amount"], effect["source"]))
        self.assertNotIn("effect.choice.optional_fixed_mana_payment", trigger.capability_dependencies)

        sentry = self.add(game.engine, "Scurrilous Sentry", zone="hand")
        core = self.add(game.engine, "Firdoch Core")
        opponent = self.add(game.engine, "Changeling Outcast", seat="C")
        other = self.add(game.engine, "Grizzly Bears")
        self.add(game.engine, "Fervor")
        land = self.add(game.engine, "Forest", zone="hand", ref="private-connive-land")
        nonland = self.add(game.engine, "Divination", zone="hand", ref="private-connive-spell")
        scenario.prepare_checkpoint(self, game, sentry, mana={"C": 5, "B": 2})
        self.cast_for(game, "A", source, reserve={"C": 3, "B": 1})
        self.assertIsNone(self.resolve(game))
        self.assertEqual("battlefield", game.state.cards[source.object_id].zone)
        self.cast(game, "A", sentry)
        self.resolve_top(game)
        types, subtypes, _ = game.engine._effective_type_parts(game.state.cards[core.object_id])
        self.assertIn("kindred", types)
        self.assertNotIn("creature", types)
        self.assertIn("villain", subtypes)
        for index, discarded in enumerate((land, nonland)):
            if index:
                self.attack(game, [(sentry, "B")])
            game = self._connive(game, discarded)
            events = [ev for ev in game.state.events if ev.code == "connive.complete"]
            self.assertEqual(index + 1, len(events))
            self.assertEqual(index, events[-1].details["nonlands_discarded"])
            self._pending_villain_counters(game, source, sentry)
            self.assertEqual((index, index, 0, 0, index), self._counters(game, source, core, opponent, other, sentry))
            game = self.replay(game, load=True)
            self.assertIsNone(self.resolve(game))
            self.assertEqual((index + 1, index + 1, 0, 0, index),
                             self._counters(game, source, core, opponent, other, sentry))
            self.assertFalse(any(c.is_token for c in game.state.cards.values()))
        self.replay(game, load=True)
        self._villain_flying()

    def _check_event_scope(self):
        # The entered permanent can lose its creature type or switch players before conniving.
        for index, mode in enumerate(("opponent", "noncreature", "empty", "ordinary")):
            with self.subTest(connive_scope=mode):
                game, source = self._villain_game(7015070 + index)
                if mode == "empty":
                    for oid in tuple(game.state.players["A"].zones["hand"]):
                        game.engine.move_card(oid, "library", log=False)
                    self.add(game.engine, "Omen Machine")
                if mode == "ordinary":
                    loot = self.add(game.engine, "Faithless Looting", zone="hand")
                    choices = [self.add(game.engine, "Forest", zone="hand", ref=f"loot-{i}") for i in range(2)]
                    scenario.prepare_checkpoint(self, game, loot, mana={"R": 1})
                    before = len(game.state.players["A"].zones["library"])
                    self.cast(game, "A", loot)
                    pending = self.resolve(game)
                    self.assertEqual(("choice.apnap", ["A"]), (pending.kind, pending.actors))
                    self.assertEqual(["pilot:A"], game.pending_principals())
                    self.assertEqual(before - 2, len(game.state.players["A"].zones["library"]))
                    offered = game.packet("pilot:A", full=True)["decision"]["ctx"]
                    refs = [card.ref for card in choices]
                    self.assertEqual(2, offered["count"])
                    self.assertLessEqual(set(refs), set(offered["options"]))
                    for viewer in ("pilot:B", "pilot:C", "pilot:D", "spectator"):
                        packet = json.dumps(game.packet(viewer, full=True))
                        for ref in refs:
                            self.assertNotIn(ref, packet)
                    command = {"action_id": "choose", "cards": refs}
                    reject(self, game, "pilot:B", command)
                    reject(self, game, "pilot:A", {**command, "cards": refs[:1]})
                    game = self.replay(game, load=True)
                    scenario.accepted_action(self, game.act, "pilot:A", command)
                    self.assertIsNone(self.resolve(game))
                    self.assertTrue(all(game.state.cards[c.object_id].zone == "graveyard" for c in choices))
                    self.assertFalse(any(e.code == "connive.complete" for e in game.state.events))
                    self.assertEqual((0,), self._counters(game, source))
                    self.replay(game, load=True)
                    continue
                sentry = self.add(game.engine, "Scurrilous Sentry", zone="hand")
                actor = "B" if mode == "opponent" else "A"
                if mode != "empty":
                    land = self.add(game.engine, "Island", seat=actor, zone="hand", ref="private-other-land")
                    self.add(game.engine, "Vedalken Orrery", seat="B")
                    answer = self.add(game.engine, "Act of Treason" if mode == "opponent" else "Song of the Dryads",
                                      zone="hand", seat="B")
                    game.state.players["B"].mana_pool.update({"C": 2, "R" if mode == "opponent" else "G": 1})
                scenario.prepare_checkpoint(self, game, sentry, mana={"C": 3, "B": 1})
                self.cast(game, "A", sentry)
                self.resolve_top(game)
                if mode != "empty":
                    self.cast(game, "B", answer, [sentry.ref])
                    self.resolve_top(game)
                    current = game.state.cards[sentry.object_id]
                    self.assertEqual(actor, current.controller)
                    self.assertEqual(mode == "opponent", "creature" in game.engine._effective_type_parts(current)[0])
                    game = self._connive(game, land, seat=actor)
                    self.assertFalse(self.trigger_count(game, source))
                else:
                    self.assertFalse(game.state.players["A"].zones["hand"])
                self.assertIsNone(self.resolve(game))
                event, = [e for e in game.state.events if e.code == "connive.complete"]
                self.assertEqual((actor, mode != "noncreature", 0),
                                 (event.details["controller"], event.details["conniver_is_creature"],
                                  event.details["nonlands_discarded"]))
                self.assertEqual((int(mode == "empty"),), self._counters(game, source))
                self.replay(game, load=True)

    def _counter_resolution(self):
        for index, mode in enumerate(("late", "departed", "stolen", "doubled", "prevented", "observers")):
            with self.subTest(resolution=mode):
                game, source = self._villain_game(7015080 + index)
                sentry = self.add(game.engine, "Scurrilous Sentry", zone="hand")
                discard = self.add(game.engine, "Island", zone="hand", ref="held-basic")
                mana = {"B": 1, "C": 3}
                if mode == "late":
                    late = self.add(game.engine, "Ghost, Spectral Saboteur", zone="hand")
                    mana.update(C=5, U=1)
                if mode in ("late", "departed", "stolen"):
                    if mode == "stolen":
                        other = self.add(game.engine, "Changeling Outcast")
                        self.add(game.engine, "Vedalken Orrery", seat="B")
                    answer = self.add(game.engine, {"late": "Turn to Frog", "departed": "Unsummon",
                                                    "stolen": "Act of Treason"}[mode], seat="B", zone="hand")
                    game.state.players["B"].mana_pool.update({"C": 2, "R": 1, "U": 1})
                if mode in ("doubled", "prevented"):
                    self.add(game.engine, "Doubling Season" if mode == "doubled" else "Solemnity")
                    other = self.add(game.engine, "Changeling Outcast")
                if mode == "observers":
                    self.add(game.engine, "Maskwood Nexus")
                    observers = [self.add(game.engine, "Herd Baloth", ref=f"observer-{n}") for n in range(2)]
                scenario.prepare_checkpoint(self, game, sentry, mana=mana)
                self.cast_for(game, "A", sentry, reserve={"C": 2, "U": 1} if mode == "late" else {})
                game = self._connive(game, discard)
                self._pending_villain_counters(game, source, sentry)
                if mode == "late":
                    self.cast(game, "A", late)
                    self.resolve_top(game)
                    self.assertEqual("battlefield", game.state.cards[late.object_id].zone)
                if mode in ("late", "departed", "stolen"):
                    self.cast(game, "B", answer, [source.ref])
                    self.resolve_top(game)
                    self.assertEqual("A", game.state.stack[-1].controller)
                if mode == "observers":
                    self.assertEqual("trigger.order", self.resolve(game).kind)
                    self.assertEqual((1, 1, 1, 1), self._counters(game, source, sentry, *observers))
                    game = self.replay(game, load=True)
                    refs = [v["id"] for v in game.packet("pilot:A", full=True)["decision"]["ctx"]["triggers"]]
                    self.assertEqual(2, len(refs))
                    order = {"action_id": "order", "triggers": refs[::-1]}
                    reject(self, game, "pilot:B", order)
                    scenario.accepted_action(self, game.act, "pilot:A", order)
                    self.assertEqual({c.object_id for c in observers}, {t.source_object_id for t in game.state.stack})
                    for _ in observers:
                        self.assertEqual("semantic.choice", self.resolve(game).kind)
                        scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "choose", "choice": "apply"})
                    self.assertIsNone(self.resolve(game))
                    tokens = [c for c in game.state.cards.values() if c.zone == "battlefield" and c.is_token]
                    self.assertEqual(2, len(tokens))
                    self.assertEqual((0, 0), self._counters(game, *tokens))
                else:
                    self.assertIsNone(self.resolve(game))
                    self.assertFalse(any(c.is_token for c in game.state.cards.values()))
                    if mode == "late":
                        self.assertNotIn("villain", game.engine._effective_type_parts(game.state.cards[source.object_id])[1])
                        self.assertEqual((0, 1), self._counters(game, source, late))
                    elif mode == "stolen":
                        self.assertEqual("B", game.state.cards[source.object_id].controller)
                        self.assertEqual((0, 1), self._counters(game, source, other))
                    elif mode == "departed":
                        self.assertEqual("hand", game.state.cards[source.object_id].zone)
                        self.assertEqual((0, 0), self._counters(game, source, sentry))
                    else:
                        self.assertEqual((2, 2) if mode == "doubled" else (0, 0), self._counters(game, source, other))
                self.replay(game, load=True)

    def _omitted_placement(self):
        from unittest.mock import patch
        from quorune import counter_placement_sets

        game, source = self._villain_game(7015090)
        other = self.add(game.engine, "Changeling Outcast")
        sentry = self.add(game.engine, "Scurrilous Sentry", zone="hand")
        held = self.add(game.engine, "Forest", zone="hand", ref="private-omission")
        scenario.prepare_checkpoint(self, game, sentry, mana={"B": 1, "C": 3})
        self.cast(game, "A", sentry)
        game = self._connive(game, held)
        self._pending_villain_counters(game, source, sentry)
        broken = self.replay(game, load=True)
        restored = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        self.assertEqual((1, 1), self._counters(game, source, other))
        with patch.object(counter_placement_sets, "_set_counter_requests", return_value=()) as omitted:
            self.assertIsNone(self.resolve(broken))
            omitted.assert_called_once()
            affected = omitted.call_args.args[0].permanents
            self.assertEqual({source.object_id, other.object_id}, {row.object_id for row in affected})
            self.assertEqual((0, 0), self._counters(broken, source, other))
            self.assertEqual(1, sum(e.code == "connive.complete" for e in broken.state.events))
        self.assertIsNone(self.resolve(restored))
        self.assertEqual((1, 1), self._counters(restored, source, other))
        self.assertEqual(authoritative_state_hash(game.state), authoritative_state_hash(restored.state))
        self.replay(restored, load=True)

    def _villain_authority(self):
        from copy import deepcopy
        from dataclasses import replace
        from capability_evidence_support import build_verified_capability_registry
        from quorune.card_programs.binding import bind_semantic_program_runtime
        from quorune.rules.capabilities import read_capability_registry_document
        from quorune.rules.evidence_storage import read_evidence_document
        from scripts.update_capability_evidence import discover_tests

        # Keep the established independent optional payment control from this module.
        robot = type(self).db.lookup("Ultron, Unlimited", fuzzy=False)
        card = self.db.lookup("Iron Monger, Sadistic Tycoon", fuzzy=False)
        specialist = "trigger.connive.controlled_creature_counters_each_villain"
        payment = "trigger.event.controlled_creature_connive_optional_token"
        fixed_set = "counter.producer.fixed_permanent_set_effect"
        profile = "commander_review"

        def compile_with(record, registry):
            return compile_oracle_card(record, capability_registry=registry, capability_profile=profile)

        original = compile_with(card, self.registry)
        ultron = compile_with(robot, self.registry)
        self.assertEqual(("exact", "exact"), (original.status, ultron.status))
        first, = [n for n in original.faces[0].nodes if n.event == "permanent.connives"]
        second, = [n for n in ultron.faces[0].nodes if n.event == "permanent.connives"]
        expected = {specialist, fixed_set, "hand.connive.fixed_count", "trigger.effect.fixed_event",
                    "trigger.placement.apnap"}
        self.assertEqual(expected, set(first.capability_dependencies))
        self.assertNotIn(payment, first.capability_closure)
        self.assertNotIn(specialist, second.capability_closure)
        self.assertNotEqual("exact", compile_with(card, None).status)
        for old, new in (("a creature you control", "an artifact you control"),
                         ("a creature you control", "a creature an opponent controls"),
                         ("each Villain you control", "each Villain creature you control"),
                         ("a +1/+1 counter", "two +1/+1 counters")):
            changed = replace(card, oracle_text=card.oracle_text.replace(old, new))
            altered = compile_with(changed, self.registry)
            self.assertFalse(any(specialist in n.capability_dependencies for n in altered.faces[0].nodes))

        raw = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
        declarations = read_evidence_document(ROOT / "platform/capability-evidence-declarations.json")
        known = set(discover_tests(ROOT).values())
        for cap in sorted(expected | {payment, "counter.placement.quantity_replacement", "combat.block.flying"}):
            with self.subTest(withdrawn=cap):
                changed = deepcopy(raw)
                row = next(r for r in changed["capabilities"] if r["id"] == cap)
                self.assertEqual("trusted", row["status"])
                row.update(status="blocked", blockers=["Withhold one controlled connive authority"],
                           dependency_fail_closed_status="not_run")
                denied = build_verified_capability_registry(
                    changed, declaration_source=declarations, discovered_test_ids=known,
                )
                failed = compile_with(robot if cap == payment else card, denied)
                self.assertNotEqual("exact", failed.status)
                blockers = {b for residual in failed.material_residuals for b in residual.blockers}
                self.assertTrue(any(f"status:{cap}:blocked" in b for b in blockers), blockers)
                self.assertFalse(any("evidence_index:unverified" in b for b in blockers), blockers)
                if cap in {specialist, fixed_set}:
                    self.assertEqual("exact", compile_with(robot, denied).status)
                if cap == payment:
                    self.assertEqual("exact", compile_with(card, denied).status)

        game, source = self._villain_game(7015091)
        trigger, = game.engine.semantics.programs_for_oracle(source.oracle_id, event="permanent.connives")
        baseline = bind_semantic_program_runtime(trigger, capability_registry=self.registry, profile=profile)
        self.assertTrue(baseline["strict"], baseline)
        effect, = trigger.effects
        for mutant in (
            replace(trigger, effects=list(second.effects)),
            replace(trigger, effects=[effect, *second.effects]),
            replace(trigger, effects=[{**effect, "amount": True}]),
            replace(trigger, effects=[{**effect, "amount": 2}]),
            replace(trigger, event_condition={"field": "controller", "op": "eq", "value": "$source.controller"}),
            replace(trigger, event_condition={"field": "conniver_is_creature", "op": "eq", "value": True}),
            replace(trigger, event="card.discarded"),
            replace(trigger, target_schema={"zones": ["battlefield"], "categories": ["permanent"], "count": 1}),
        ):
            self.assertFalse(bind_semantic_program_runtime(
                mutant, capability_registry=self.registry, profile=profile,
            )["strict"])
        for cap in sorted(expected):
            reduced = tuple(k for k in trigger.capability_dependencies if k != cap)
            mutated = replace(trigger, capability_dependencies=reduced,
                              capability_closure=self.registry.closure(reduced, profile=profile).to_dict())
            binding = bind_semantic_program_runtime(mutated, capability_registry=self.registry, profile=profile)
            self.assertIn("capability:undeclared_runtime_dependency:" + cap, binding["blockers"])
        self.assertEqual(original.semantic_hash, compile_with(card, self.registry).semantic_hash)

    def test_villain_set_after_connive_boundary_and_replay(self):
        self._check_event_scope()
        self._counter_resolution()
        self._omitted_placement()
        self._villain_authority()


class ControlledConniveScopeTests(unittest.TestCase):
    def test_native_occurrence_type_and_controller(self):
        from _quorune_rules_native import native_connive_creature_occurrence as matches
        self.assertTrue(matches(True,['artifact','creature']));self.assertFalse(matches(False,['creature']))
        self.assertFalse(matches(True,['artifact']))
