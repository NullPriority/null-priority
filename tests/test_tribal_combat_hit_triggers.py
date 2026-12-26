"""Printed per-dealer combat triggers with the ordinary damage and token owners."""

from dataclasses import replace
import json
import unittest
from unittest.mock import patch

import scenario_protocol_fixture as scenario
from common import resolve_pinned_card_db
from inherited_composition_fixture import InheritedNativeFixture
from native_database_fixture import native_database_teardown
from optional_result_followup_fixture import OptionalResultFollowupFixture
from runtime_assertion_support import assert_rejected_action_preserves_state_hash
from test_controller_creature_keyword_absence import register_card

from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.tribal_combat_hit_triggers import CAPABILITY

NAME = "Tyranid Harridan"
PROFILE = "commander_review"
TOKEN = "Tyranid Gargoyle Token"


class TribalCombatHitTriggerTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db = CardDatabase(resolve_pinned_card_db())
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Per-player combat damage", [
            DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Plains", 30),
        ], ["Isamaru, Hound of Konda"])

    tearDownClass = native_database_teardown(temporary_attribute=None)

    def world(self, seed, *, zone="battlefield"):
        game = self.session(seed)
        game.state.config.semantic_policy = "trusted_only"
        source = self.add(game.engine, NAME, ref="observer", zone=zone)
        if zone == "battlefield":
            source.acquired_control_turn_count = -1
        self.assert_closed(game, source)
        return game, source

    def hits(self, game):
        return [item for item in game.state.stack
                if item.kind == "triggered_ability" and item.context.get("event") == "damage.dealt"]

    def tokens(self, game):
        return [c for c in game.state.cards.values()
                if c.zone == "battlefield" and c.is_token and c.printed_name == TOKEN]

    def hit(self, game, observer, dealer, player, amount):
        self.until(game, lambda g: bool(self.hits(g)) or g.state.step == "end_combat")
        item, = self.hits(game)
        self.assertEqual(observer.object_id, item.source_object_id)
        event = item.context
        self.assertIs(event["combat"], True)
        # Trigger placement pins the observer. The damage receipt still identifies the dealer.
        self.assertEqual(observer.logical_object_id, event["source_logical_object_id"])
        self.assertEqual((f"{dealer.logical_object_id}|battlefield", dealer.ref, "player", player, amount), (
            event["source_identity_key"], event["source"], event["target_kind"],
            event["target"], event["amount"],
        ))
        return event

    def accept(self, game, seat, command):
        scenario.accepted_action(self, game.act, "pilot:" + seat, command)

    def reject(self, game, seat, command):
        assert_rejected_action_preserves_state_hash(self, game, "pilot:" + seat, command)

    def lose_types(self, game, changeling, dealer):
        self.priority(game, "A")
        ability, = [row for row in game.engine._activated_abilities(changeling)
                    if "loses all creature types" in row.effect_text.casefold()]
        self.accept(game, "A", {"action_id": "activate:" + changeling.ref + ":" + ability.ability_id,
                                "targets": [dealer.ref], "pay": "auto"})
        self.resolve_top(game)
        self.assertFalse(game.engine._effective_type_parts(game.state.cards[dealer.object_id])[1])

    def test_harridan_paid_cast_flying_ward(self):
        for i, (seat, available, pay) in enumerate((("B", 4, True), ("B", 4, False),
                                                   ("B", 3, False), ("A", 0, False))):
            with self.subTest(seat=seat, available=available, pay=pay):
                game, source = self.world(30120100 + i, zone="hand")
                bounce = self.add(game.engine, "Unsummon", zone="hand", seat=seat)
                self.prepare(game, mana={"C": 4, "G": 1, "U": 1})
                game.state.players[seat].mana_pool.update({"U": 2} if seat == "A" else {"U": 1, "C": available})
                self.checkpoint(game)
                self.cast_for(game, "A", source, reserve={"U": 1} if seat == "A" else {})
                self.assertIsNone(self.resolve(game))
                current = game.state.cards[source.object_id]
                self.assertEqual("battlefield", current.zone)
                data = game.engine._effective_card_data(current)
                self.assertEqual(("4", "4"), (str(data["power"]), str(data["toughness"])))
                self.assertIn("flying", game.engine._combat_keywords(current))
                self.assertEqual(int(seat == "A"), sum(game.state.players["A"].mana_pool.values()))
                self.cast_for(game, seat, bounce, [current.ref])
                if seat == "A":
                    self.assertEqual(1, len(game.state.stack))
                else:
                    spell, trigger = game.state.stack
                    self.assertEqual("builtin:ward", trigger.semantic_key)
                    self.assertEqual(spell.ref, trigger.context["target_stack"])
                    pending = self.resolve(game)
                    self.assertEqual(("semantic.choice", ["B"]), (pending.kind, list(pending.actors)))
                    self.assertEqual({"GENERIC": 4}, pending.payload_by_actor["B"]["cost"])
                    self.assertEqual(available >= 4, pending.payload_by_actor["B"]["payable"])
                    payment = {"action_id": "choose", "pay": True, "plan": "auto"}
                    self.reject(game, "C", payment)
                    if available < 4:
                        self.reject(game, "B", payment)
                    game = self.replay(game, load=True)
                    reply = payment if pay else {"action_id": "choose", "pay": False}
                    self.accept(game, "B", reply)
                    self.reject(game, "B", reply)
                    self.assertEqual(available - 4 * int(pay), sum(game.state.players["B"].mana_pool.values()))
                    self.assertEqual(pay, any(s.ref == spell.ref for s in game.state.stack))
                self.assertIsNone(self.resolve(game))
                self.assertEqual("hand" if pay or seat == "A" else "battlefield",
                                 game.state.cards[source.object_id].zone)
                self.assertEqual("graveyard", game.state.cards[bounce.object_id].zone)
                self.replay(game, load=True)

        game, source = self.world(30120115)
        ground = self.add(game.engine, "Grizzly Bears", seat="B")
        reach = self.add(game.engine, "Giant Spider", seat="B")
        scenario.prepare_checkpoint(self, game, reach)
        self.attack(game, [(source, "B")])
        self.block_flyer(game, source, ground, reach)
        self.no_hit(game)
        self.assertEqual(("graveyard", 40), (game.state.cards[reach.object_id].zone, game.state.players["B"].life))
        self.replay(game, load=True)

    def test_harridan_self_or_other_identity(self):
        game, source = self.world(30120110)
        other = self.add(game.engine, NAME, ref="other-copy")
        changer = self.add(game.engine, "Amoeboid Changeling")
        bear = self.add(game.engine, "Grizzly Bears")
        bear.acquired_control_turn_count = changer.acquired_control_turn_count = -1
        scenario.prepare_checkpoint(self, game, changer, other)
        self.lose_types(game, changer, source)
        self.attack(game, [(source, "B"), (bear, "C")])
        event = self.hit(game, source, source, "B", 4)
        self.assertNotIn("tyranid", event["source_subtypes"])
        self.assertEqual((36, 38), (game.state.players["B"].life, game.state.players["C"].life))
        self.assertEqual(0, self.trigger_count(game, other))
        self.resolve_top(game)
        self.assertEqual(1, len(self.tokens(game)))
        self.assertFalse(self.hits(game))
        self.replay(game, load=True)

    def test_harridan_controller_and_type(self):
        game, source = self.world(30120111)
        foreign = self.add(game.engine, NAME, seat="B", ref="foreign-observer")
        dealer = self.add(game.engine, "Universal Automaton", seat="B")
        theft = self.add(game.engine, "Act of Treason", zone="hand")
        changer = self.add(game.engine, "Amoeboid Changeling")
        changer.acquired_control_turn_count = -1
        scenario.prepare_checkpoint(self, game, dealer, foreign, theft, changer, mana={"R": 1, "C": 2})
        self.cast_for(game, "A", theft, [dealer.ref])
        self.assertIsNone(self.resolve(game))
        dealer = game.state.cards[dealer.object_id]
        self.assertEqual(("A", "B"), (dealer.controller, dealer.owner))
        self.attack(game, [(dealer, "C")])
        event = self.hit(game, source, dealer, "C", 1)
        self.assertEqual("A", event["source_controller"])
        self.assertIn("tyranid", event["source_subtypes"])
        self.assertEqual(0, self.trigger_count(game, foreign))
        self.lose_types(game, changer, dealer)
        self.assertIn("tyranid", self.hits(game)[0].context["source_subtypes"])
        self.resolve_top(game)
        token, = self.tokens(game)
        self.assertEqual("A", token.controller)
        self.replay(game, load=True)

    def test_harridan_two_dealers_and_steps(self):
        game, source = self.world(30120112)
        extra = self.add(game.engine, "Universal Automaton", ref="same-player")
        split = self.add(game.engine, "Universal Automaton", ref="other-player")
        extra.acquired_control_turn_count = split.acquired_control_turn_count = -1
        strobe = self.add(game.engine, "Assault Strobe", zone="hand")
        scenario.prepare_checkpoint(self, game, strobe, extra, mana={"R": 1})
        self.cast_for(game, "A", strobe, [source.ref])
        self.assertIsNone(self.resolve(game))
        self.attack(game, [(source, "C"), (extra, "C"), (split, "D")])
        first = self.hit(game, source, source, "C", 4)
        self.assertEqual(1, first["damage_step"])
        self.assertIs(first["first_strike_step"], True)
        self.resolve_top(game)
        self.assertEqual(1, len(self.tokens(game)))
        self.until(game, lambda g: g.state.pending_decision.kind == "trigger.order")
        batch = game.state.pending_trigger_batches[0]
        self.assertEqual("A", batch.apnap_order[0])
        group, = [entry for entry in batch.groups if entry.controller == "A"]
        refs = [item.ref for item in group.items]
        self.assertEqual(3, len(set(refs)))
        self.reject(game, "A", {"action_id": "order", "triggers": refs[:-1]})
        self.reject(game, "B", {"action_id": "order", "triggers": refs})
        game = self.replay(game, load=True)
        self.accept(game, "A", {"action_id": "order", "triggers": refs[::-1]})
        events = [item.context for item in self.hits(game)]
        self.assertCountEqual([(source.ref, "C", 4), (extra.ref, "C", 1), (split.ref, "D", 1)],
                              [(event["source"], event["target"], event["amount"]) for event in events])
        self.assertEqual(1, len({event["event_id"] for event in events}))
        dealers = {card.ref: card.logical_object_id for card in (source, extra, split)}
        for event in events:
            self.assertNotEqual(first["event_id"], event["event_id"])
            # Both steps belong to the same two-step combat.
            self.assertIs(event["first_strike_step"], True)
            self.assertEqual(2, event["damage_step"])
            self.assertEqual(source.logical_object_id, event["source_logical_object_id"])
            self.assertEqual(dealers[event["source"]] + "|battlefield", event["source_identity_key"])
        self.assertEqual((31, 39), (game.state.players["C"].life, game.state.players["D"].life))
        for quantity in (2, 3, 4):
            self.resolve_top(game)
            self.assertEqual(quantity, len(self.tokens(game)))
        self.assertFalse(game.state.stack)
        self.replay(game, load=True)

    def test_harridan_wrong_damage_and_prevention(self):
        game, source = self.world(30120113)
        fire = self.add(game.engine, "Soul's Fire", zone="hand")
        fog = self.add(game.engine, "Fog", seat="C", zone="hand")
        game.state.players["C"].mana_pool["G"] = 1
        scenario.prepare_checkpoint(self, game, fire, fog, mana={"R": 1, "C": 2})
        self.cast_for(game, "A", fire, [source.ref, "B"])
        self.resolve_top(game)
        self.assertEqual(36, game.state.players["B"].life)
        self.assertFalse(self.hits(game))
        self.cast_for(game, "C", fog)
        self.resolve_top(game)
        self.attack(game, [(source, "C")])
        self.no_hit(game)
        self.assertEqual(40, game.state.players["C"].life)
        self.replay(game, load=True)

        game, source = self.world(30120114)
        walker = self.add(game.engine, "Jace Beleren", seat="B")
        walker.counters["loyalty"] = 6
        battle = self.add(game.engine, "Invasion of Zendikar // Awakened Skyclave", seat="C")
        battle.battle_protector = "B"
        battle.counters["defense"] = 5
        other = self.add(game.engine, "Universal Automaton")
        other.acquired_control_turn_count = -1
        scenario.prepare_checkpoint(self, game, other)
        self.attack(game, [(source, walker.ref), (other, battle.ref)])
        self.no_hit(game)
        self.assertEqual(2, game.state.cards[walker.object_id].counters["loyalty"])
        self.assertEqual(4, game.state.cards[battle.object_id].counters["defense"])
        self.replay(game, load=True)

    def no_hit(self, game):
        self.until(game, lambda g: bool(self.hits(g)) or g.state.step == "end_combat")
        self.assertFalse(self.hits(game))
        self.assertFalse(self.tokens(game))

    def block_flyer(self, game, flyer, ground, reach):
        self.until(game, lambda g: g.state.pending_decision.kind == "combat.blockers")
        offers = game.packet("pilot:B", full=True)["decision"]["ctx"]["legal_blocks"]
        self.assertNotIn(flyer.ref, offers.get(ground.ref, ()))
        self.assertIn(flyer.ref, offers[reach.ref])
        self.reject(game, "B", {"action_id": "block", "blocks": {ground.ref: flyer.ref}})
        self.accept(game, "B", {"action_id": "block", "blocks": {reach.ref: flyer.ref}})

    def test_harridan_token_replay_and_response(self):
        game, source = self.world(30120116)
        bounce = self.add(game.engine, "Unsummon", zone="hand", ref="private-bounce")
        island = self.add(game.engine, "Island")
        self.assert_closed(game, island)
        scenario.prepare_checkpoint(self, game, bounce)
        self.attack(game, [(source, "D")])
        self.hit(game, source, source, "D", 4)
        self.assertFalse(self.tokens(game))
        self.assertNotIn(bounce.ref, json.dumps(game.packet("pilot:D", full=True)))
        game = self.replay(game, load=True)
        self.cast_for(game, "A", bounce, [source.ref])
        self.resolve_top(game)
        self.assertEqual("hand", game.state.cards[source.object_id].zone)
        self.assertEqual(1, len(self.hits(game)))
        self.resolve_top(game)
        token, = self.tokens(game)
        data = game.engine._effective_card_data(token)
        self.assertEqual(("A", "A", "1", "1"), (
            token.owner, token.controller, str(data["power"]), str(data["toughness"]),
        ))
        self.assertEqual({"U"}, set(data["colors"]))
        self.assertEqual({"tyranid", "gargoyle"}, set(game.engine._effective_type_parts(token)[1]))
        self.assertIn("flying", game.engine._combat_keywords(token))
        for seat in "ABCD":
            self.assertIn(token.ref, json.dumps(game.packet("pilot:" + seat, full=True)))
        self.replay(game, load=True)

        game, source = self.world(30120117)
        ground = self.add(game.engine, "Grizzly Bears", seat="B")
        reach = self.add(game.engine, "Giant Spider", seat="B")
        scenario.prepare_checkpoint(self, game, reach)
        self.attack(game, [(source, "D")])
        self.hit(game, source, source, "D", 4)
        self.resolve_top(game)
        token, = self.tokens(game)
        for seat in "BCDA":
            OptionalResultFollowupFixture.finish_turn(self, game)
            self.assertEqual(seat, game.state.active_player)
        self.attack(game, [(token, "B")])
        self.until(game, lambda g: g.state.pending_decision.kind == "combat.blockers")
        offers = game.packet("pilot:B", full=True)["decision"]["ctx"]["legal_blocks"]
        self.assertNotIn(token.ref, offers.get(ground.ref, ()))
        self.assertIn(token.ref, offers[reach.ref])
        self.reject(game, "B", {"action_id": "block", "blocks": {ground.ref: token.ref}})
        self.accept(game, "B", {"action_id": "block", "blocks": {}})
        self.hit(game, source, token, "B", 1)
        self.resolve_top(game)
        self.assertEqual(2, len(self.tokens(game)))
        self.replay(game, load=True)

    def test_harridan_omit_restore(self):
        record = self.db.lookup(NAME, fuzzy=False)
        opts = {"capability_registry": self.registry, "capability_profile": PROFILE}
        ir = compile_oracle_card(record, **opts)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        trigger, = [n for n in ir.faces[0].nodes if n.event == "damage.dealt"]
        self.assertEqual(record.oracle_text.splitlines()[1], trigger.text)
        self.assertEqual(2, trigger.span.line)
        report, registry = register_card(self.db, self.registry, NAME)
        self.assertTrue(report["strict_capability_ready"], report["blockers"])
        self.assertEqual("capability_closed", report["trust_basis"])
        group = registry.programs_for_oracle(record.oracle_id)
        self.assertEqual(2, len(group))
        hit, = [p for p in group if p.event == "damage.dealt"]
        expected = {CAPABILITY, "trigger.event.normalized_damage", "trigger.effect.fixed_event",
                    "trigger.placement.apnap", "combat.block.flying", "token.creation.fixed_definition"}
        self.assertEqual(expected, set(hit.capability_dependencies))
        for cap in sorted(expected | {"combat.block.reach", "trigger.keyword.ward.fixed_generic"}):
            with self.subTest(withdrawn=cap):
                self.assert_shared_capability_required(record.oracle_id, cap)
        for program in group:
            for cap in program.capability_dependencies:
                with self.subTest(omitted=cap, program=program.key):
                    deps = tuple(d for d in program.capability_dependencies if d != cap)
                    changed = replace(program, capability_dependencies=deps,
                                      capability_closure=self.registry.closure(deps, profile=PROFILE).to_dict())
                    denied = bind_semantic_program_runtime(changed, capability_registry=self.registry, profile=PROFILE)
                    self.assertFalse(denied["strict"], denied)
                    self.assertIn("capability:undeclared_runtime_dependency:" + cap, denied["blockers"])

        for old, new in (("another", "another nontoken"), ("you control", "an opponent controls"),
                         ("combat damage", "damage"), ("a player", "a planeswalker"),
                         ("1/1 blue", "2/2 blue"), ("with flying", "with flying and haste")):
            with self.subTest(substitute=new):
                changed = replace(record, oracle_text=record.oracle_text.replace(old, new))
                self.assertNotEqual("exact", compile_oracle_card(changed, **opts).status)
        for changed in (
            replace(hit, event_condition={"field": "combat", "op": "eq", "value": True}),
            replace(hit, event="damage.dealt.self"),
            replace(hit, coverage=[*hit.coverage, "one_or_more_event_batch"]),
            replace(hit, effects=[{**hit.effects[0], "quantity": True}]),
            replace(hit, effects=[{**hit.effects[0], "controller": "$context.target"}]),
            replace(hit, effects=[{**hit.effects[0], "characteristics": {
                **hit.effects[0]["characteristics"], "keywords": [],
            }}]),
        ):
            denied = bind_semantic_program_runtime(changed, capability_registry=self.registry, profile=PROFILE)
            self.assertFalse(denied["strict"], denied)
            self.assertTrue(any("runtime_tribal_combat_hit:invalid:" in b for b in denied["blockers"]), denied)
        with patch("quorune.compiler.tribal_combat_hit_triggers.trigger_node", return_value=None):
            omitted = compile_oracle_card(record, **opts)
            self.assertNotEqual("exact", omitted.status)
            self.assertTrue(omitted.faces[0].nodes[0].exact)
        self.assertTrue(bind_semantic_program_runtime(hit, capability_registry=self.registry, profile=PROFILE)["strict"])
        with patch("quorune.rules.tribal_combat_hit_triggers.matches_occurrence", return_value=False) as omitted_match:
            denied = bind_semantic_program_runtime(hit, capability_registry=self.registry, profile=PROFILE)
            self.assertFalse(denied["strict"], denied)
            omitted_match.assert_called()
            self.assertTrue(any(b.startswith("runtime_tribal_combat_hit:invalid:") for b in denied["blockers"]))
        restored, _ = register_card(self.db, self.registry, NAME)
        self.assertTrue(restored["strict_capability_ready"], restored["blockers"])
        game, source = self.world(30120118)
        scenario.prepare_checkpoint(self, game, source)
        self.attack(game, [(source, "B")])
        self.hit(game, source, source, "B", 4)
        self.resolve_top(game)
        self.assertEqual(1, len(self.tokens(game)))
        self.replay(game, load=True)
