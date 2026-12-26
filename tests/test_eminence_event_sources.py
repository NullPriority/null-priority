"""Printed dual-zone triggers on real commander cards, paid casts and declared attacks."""

from dataclasses import replace
import json
import unittest
from unittest.mock import patch

import scenario_protocol_fixture as scenario
from capability_evidence_support import build_verified_capability_registry
from common import DB_PATH, ROOT, keep_all
from fixture_db_support import attach_fixture_db_deck
from inherited_composition_fixture import InheritedNativeFixture
from native_database_fixture import native_database_teardown
from runtime_assertion_support import assert_rejected_action_preserves_state_hash
from test_controller_creature_keyword_absence import register_card
import test_command_zone_commander_return as command_cases

from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.deck import DeckDefinition, DeckEntry
from quorune.model import GameConfig
from quorune.oracle_ir import compile_oracle_card
from quorune.rules import eminence_event_sources as owner
from quorune.rules.capabilities import read_capability_registry_document
from quorune.session import CommanderSession


EDGAR = "Edgar Markov"
SIDAR = "Sidar Jabari of Zhalfir"
IDS = {EDGAR: "41e2790d-49f5-4e98-b8d9-04179f47f13a", SIDAR: "b229f314-a5e5-41a3-a8c6-217a3c5a61c3"}
PROFILE = "commander_review"


class EminenceEventSourceTests(InheritedNativeFixture, unittest.TestCase):
    _choose = command_cases.CommandZoneUpkeepTriggerTests._choose
    _beacon_to_hand = command_cases.CommandZoneUpkeepTriggerTests._beacon_to_hand

    @classmethod
    def setUpClass(cls):
        attach_fixture_db_deck(cls, DB_PATH, "Dual-zone triggers", commander="Isamaru, Hound of Konda", land="Plains")

    tearDownClass = native_database_teardown(temporary_attribute=None)

    def _scene(self, name, seed, *, seat="A"):
        deck = DeckDefinition("Eminence", [DeckEntry(name, 1, "commander"), DeckEntry("Plains", 40)], [name])
        game = CommanderSession.create(
            self.db, {s: deck if s == seat else self.deck for s in "ABCD"}, first_player="A", seed=seed,
            config=GameConfig(seed=seed, auto_pass_empty_priority=False),
        )
        keep_all(game)
        self.until(game, lambda g: g.state.step == "upkeep" and g.state.pending_decision.kind == "priority")
        source, = [game.state.cards[oid] for oid in game.state.players[seat].zones["command"]]
        self.assertEqual((IDS[name], seat, "command", True), (source.oracle_id, source.owner, source.zone, source.is_commander))
        self.assert_closed(game, source)
        game.state.config.semantic_policy = "trusted_only"
        return game, source

    def _start(self, game, *support, mana=None):
        scenario.prepare_checkpoint(self, game, *support, mana=mana)

    def _queued(self, game, source, *, controller="A"):
        item, = [s for s in game.state.stack if s.source_object_id == source.object_id and s.kind == "triggered_ability"]
        live = game.state.cards[source.object_id]
        self.assertEqual(f"{source.oracle_id}:trigger:front:n1:active-zone:{live.zone}", item.semantic_key)
        self.assertEqual((controller, live.zone, live.logical_object_id, controller),
                         (item.controller, item.context["source_zone"], item.context["source_logical_object_id"],
                          item.context["intervening_condition_controller"]))
        self.assertEqual([], item.targets)
        self.assertEqual("priority", game.state.pending_decision.kind)
        return item

    def _tokens(self, game, amount, controller="A"):
        tokens = [card for card in game.state.cards.values() if card.zone == "battlefield" and card.is_token]
        self.assertEqual(amount, len(tokens))
        for card in tokens:
            data = game.engine._effective_card_data(card)
            self.assertEqual(controller, card.controller)
            self.assertEqual({"B"}, set(data["colors"]))
            self.assertIn("Vampire", data["type_line"])
            self.assertEqual([1, 1], [game.engine._numeric_stat(card.object_id, k) for k in ("power", "toughness")])

    def _body(self, game, name="Universal Automaton", *, seat="A", ref="declared-knight"):
        body = self.add(game.engine, name, seat=seat, ref=ref)
        body.acquired_control_turn_count = -1
        return body

    def _discard(self, game, actor="A"):
        pending = self.resolve(game)
        self.assertEqual(("choice.apnap", [actor]), (pending.kind, pending.actors))
        (ref, *_) = game.packet("pilot:" + actor, full=True)["decision"]["ctx"]["options"]
        scenario.accepted_action(self, game.act, "pilot:" + actor, {"action_id": "choose", "cards": [ref]})
        self.assertIsNone(self.resolve(game))

    def test_edgar_cast_identity_and_zones(self):
        for i, (seat, spell, expected) in enumerate((
            ("A", "Vampire Nighthawk", 1), ("A", "Universal Automaton", 1),
            ("A", "Memnite", 0), ("B", "Vampire Nighthawk", 0),
        )):
            with self.subTest(seat=seat, spell=spell):
                game, source = self._scene(EDGAR, 6034100 + i)
                subject = self.add(game.engine, spell, seat=seat, zone="hand")
                scenario.prepare_checkpoint(self, game, subject, active=seat, actor=seat, mana={"C": 1, "B": 2})
                self.cast_for(game, seat, subject)
                self.assertEqual(expected, self.trigger_count(game, source))
                if expected:
                    self._queued(game, source)
                self.assertIsNone(self.resolve(game))
                self._tokens(game, expected)
                self.replay(game, load=True)

        game, source = self._scene(EDGAR, 6034108)
        victim = self.add(game.engine, "Vampire Nighthawk", zone="graveyard")
        reanimate = self.add(game.engine, "Reanimate", zone="hand")
        self._start(game, victim, reanimate, mana={"B": 1})
        self.cast_for(game, "A", reanimate, [victim.ref])
        self.assertIsNone(self.resolve(game))
        self.assertEqual("battlefield", game.state.cards[victim.object_id].zone)
        self._tokens(game, 0)
        self.replay(game, load=True)

        game, source = self._scene(EDGAR, 6034109)
        second = self.add(game.engine, EDGAR, ref="second-source")
        spell = self.add(game.engine, "Vampire Nighthawk", zone="hand")
        self._start(game, second, spell, mana={"B": 2, "C": 1})
        self.cast_for(game, "A", spell)
        self.until(game, lambda g: g.state.pending_decision.kind == "priority" and len(g.state.stack) == 3)
        self._queued(game, source)
        self._queued(game, second)
        self.assertIsNone(self.resolve(game))
        self._tokens(game, 2)
        self.replay(game, load=True)

        # A second, independent source observes the commander spell from a nonhand zone.
        game, source = self._scene(EDGAR, 6034110)
        other = self.add(game.engine, EDGAR, ref="other-source")
        counter = self.add(game.engine, "Counterspell", zone="hand", seat="B")
        game.state.players["B"].mana_pool["U"] = 2
        self._start(game, other, counter, mana={"C": 3, "R": 1, "W": 1, "B": 1})
        self.cast_for(game, "A", source)
        self.assertEqual(0, self.trigger_count(game, source))
        self._queued(game, other)
        self.assertEqual("command", game.state.stack[-1].context["from"])
        self.cast_for(game, "B", counter, [game.state.stack[0].ref])
        self.assertEqual("state.commander_zone", self.resolve(game).kind)
        scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "command"})
        self.assertIsNone(self.resolve(game))
        self._tokens(game, 1)
        self.replay(game, load=True)

        game, source = self._scene(EDGAR, 6034111, seat="B")
        stolen = self.add(game.engine, EDGAR, seat="B", ref="stolen-source")
        game.engine.change_control(stolen.object_id, "A", reason="Borrow a battlefield observer before casting")
        subject = self.add(game.engine, "Vampire Nighthawk", zone="hand")
        self._start(game, stolen, subject, mana={"C": 1, "B": 2})
        self.cast_for(game, "A", subject)
        self._queued(game, stolen)
        self.assertEqual(0, self.trigger_count(game, source))
        self.assertIsNone(self.resolve(game))
        self._tokens(game, 1)
        self.replay(game, load=True)

    def test_edgar_intervening_and_replay(self):
        for i, response in enumerate(("beacon", "counter", "replacement", "blink", "theft", "command")):
            with self.subTest(response=response):
                game, commander = self._scene(EDGAR, 6034120 + i)
                subject = self.add(game.engine, "Vampire Nighthawk", zone="hand")
                source = commander
                reserve = {"B": 2, "C": 1}
                if response in {"blink", "theft", "command"}:
                    reserve.update({"C": 4, "W": 2, "B": 3, "R": 1})
                if response == "beacon":
                    reply = self.add(game.engine, "Command Beacon")
                elif response == "replacement":
                    reply = self.add(game.engine, "Anointed Procession")
                elif response == "blink":
                    reply = self.add(game.engine, "Cloudshift", zone="hand")
                else:
                    reply = self.add(game.engine, {"counter": "Counterspell", "command": "Murder",
                                                  "theft": "Turn Against"}[response], zone="hand", seat="B")
                    game.state.players["B"].mana_pool.update({"C": 4, "B": 2, "U": 2, "R": 1})
                self._start(game, subject, reply, mana=reserve)
                if response in {"blink", "theft", "command"}:
                    self.cast_for(game, "A", source, reserve={"B": 2, "C": 1, "W": 1})
                    self.assertIsNone(self.resolve(game))
                    source = game.state.cards[commander.object_id]
                self.cast_for(game, "A", subject, reserve={"W": 1} if response == "blink" else {})
                item = self._queued(game, source)
                game = self.replay(game, load=True)
                self.assertEqual(item.ref, self._queued(game, source).ref)
                if response == "beacon":
                    self._beacon_to_hand(game, reply)
                elif response == "counter":
                    self.cast_for(game, "B", reply, [game.state.stack[0].ref])
                elif response == "theft":
                    self.cast_for(game, "B", reply, [source.ref])
                elif response == "blink":
                    self.cast_for(game, "A", reply, [source.ref])
                elif response == "command":
                    self.cast_for(game, "B", reply, [source.ref])
                    self.assertEqual("state.commander_zone", self.resolve(game).kind)
                    scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "command"})
                self.assertIsNone(self.resolve(game))
                current = game.state.cards[source.object_id]
                if response == "theft":
                    self.assertEqual("B", current.controller)
                elif response == "counter":
                    self.assertEqual("graveyard", game.state.cards[subject.object_id].zone)
                if response in {"blink", "command", "beacon"}:
                    self.assertNotEqual(item.context["source_logical_object_id"], current.logical_object_id)
                    self.assertEqual({"blink": "battlefield", "command": "command", "beacon": "hand"}[response], current.zone)
                    self.assertTrue(any(e.code == "stack.trigger.removed" and e.details.get("stack") == item.ref
                                        for e in game.state.events))
                self._tokens(game, {"replacement": 2, "theft": 1, "counter": 1}.get(response, 0))
                self.replay(game, load=True)

    def _put_attacking(self, name, seed):
        game, source = self._scene(name, seed)
        boar = self._body(game, "Ilharg, the Raze-Boar")
        entrant = self.add(game.engine, EDGAR if name == EDGAR else "Universal Automaton", zone="hand")
        self._start(game, boar, entrant)
        self.attack(game, [(boar, "B")])
        self.assertEqual("semantic.choice", self.resolve(game).kind)
        self._choose(game, card=entrant.ref)
        self._choose(game, choice="C")
        self.assertIsNone(self.resolve(game))
        self.assertEqual("C", game.state.combat.attackers[entrant.object_id])
        self.assertEqual(0, game.state.cards[entrant.object_id].counters.get("+1/+1", 0))
        self.assertEqual(0, self.trigger_count(game, source))
        self._tokens(game, 0)
        self.replay(game, load=True)

    def test_edgar_paid_attack_and_counters(self):
        self._put_attacking(EDGAR, 6034129)
        game, source = self._scene(EDGAR, 6034130)
        loyal = self._body(game)
        foreign = self._body(game, seat="C", ref="foreign-vampire")
        gone = self._body(game, ref="leaving-vampire")
        reply = self.add(game.engine, "Unsummon", seat="B", zone="hand")
        self.add(game.engine, "Island", seat="B")
        self._start(game, loyal, foreign, gone, reply, mana={"R": 1, "W": 1, "B": 1, "C": 3})
        self.cast_for(game, "A", source)
        self.assertEqual(0, sum(game.state.players["A"].mana_pool.values()))
        self.assertEqual(0, self.trigger_count(game, source))
        self.assertIsNone(self.resolve(game))
        self._tokens(game, 0)
        source = game.state.cards[source.object_id]
        self.assertTrue({"haste", "first strike"} <= set(game.engine._combat_keywords(source)))
        self.assertEqual([4, 4], [game.engine._numeric_stat(source.object_id, k) for k in ("power", "toughness")])
        self.attack(game, [(source, "B")])
        trigger, = game.state.stack
        self.assertEqual(source.oracle_id + ":trigger:front:n3", trigger.semantic_key)
        self.cast_for(game, "B", reply, [gone.ref])
        self.assertIsNone(self.resolve(game))
        for body, amount in ((source, 1), (loyal, 1), (foreign, 0), (gone, 0)):
            self.assertEqual(amount, game.state.cards[body.object_id].counters.get("+1/+1", 0))
        self.until(game, lambda g: g.state.players["B"].life == 35)
        self.assertTrue(game.state.combat.first_strike_step)
        self.until(game, lambda g: g.state.phase == "postcombat_main")
        self.assertEqual(35, game.state.players["B"].life)
        self.replay(game, load=True)

    def test_sidar_dual_zone_incarnation(self):
        for i, response in enumerate(("beacon", "dead", "borrowed", "stolen_after", "blink")):
            with self.subTest(response=response):
                game, source = self._scene(SIDAR, 6034140 + i, seat="B" if response == "borrowed" else "A")
                attacker = self._body(game)
                if response == "beacon":
                    reply = self.add(game.engine, "Command Beacon")
                elif response == "borrowed":
                    source = self.add(game.engine, SIDAR, seat="B")
                    game.engine.change_control(source.object_id, "A", reason="Borrow the printed battlefield source")
                    reply = self.add(game.engine, "Unsummon", seat="B", zone="hand")
                    self.add(game.engine, "Island", seat="B")
                elif response == "blink":
                    reply = self.add(game.engine, "Cloudshift", zone="hand")
                    self.add(game.engine, "Plains")
                else:
                    reply = self.add(game.engine, "Murder" if response == "dead" else "Turn Against",
                                     zone="hand", seat="B")
                    for j in range(5):
                        self.add(game.engine, "Swamp" if response == "dead" else "Mountain", seat="B", ref=f"reply-{j}")
                self._start(game, source, reply, mana={"C": 1, "W": 1, "U": 1, "B": 1})
                if response not in {"beacon", "borrowed"}:
                    self.cast_for(game, "A", source)
                    self.assertIsNone(self.resolve(game))
                self.attack(game, [(attacker, "C")])
                trigger = self._queued(game, source)
                before = sum(e.code == "card.draw" and e.actor == "A" for e in game.state.events)
                if response == "beacon":
                    self._beacon_to_hand(game, reply)
                else:
                    target = attacker if response == "borrowed" else source
                    self.cast_for(game, "A" if response == "blink" else "B", reply, [target.ref])
                if response == "dead":
                    self.assertEqual("state.commander_zone", self.resolve(game).kind)
                    scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "command"})
                if response in {"borrowed", "stolen_after"}:
                    self._discard(game)
                    self.assertEqual("B" if response == "stolen_after" else "A",
                                     game.state.cards[source.object_id].controller)
                else:
                    self.assertIsNone(self.resolve(game))
                    self.assertNotEqual(trigger.context["source_logical_object_id"], game.state.cards[source.object_id].logical_object_id)
                    self.assertTrue(any(e.code == "stack.trigger.removed" and e.details.get("stack") == trigger.ref
                                        for e in game.state.events))
                self.assertEqual(before + int(response in {"borrowed", "stolen_after"}),
                                 sum(e.code == "card.draw" and e.actor == "A" for e in game.state.events))
                self.replay(game, load=True)

    def test_sidar_declared_knights(self):
        self._put_attacking(SIDAR, 6034148)
        game, source = self._scene(SIDAR, 6034149)
        attacker = self._body(game)
        assault = self.add(game.engine, "Relentless Assault", zone="hand")
        for j in range(4):
            self.add(game.engine, "Mountain", ref=f"assault-mana-{j}")
        self._start(game, attacker, assault)
        self.attack(game, [(attacker, "B")])
        first = self._queued(game, source)
        self.assertEqual("choice.apnap", self.resolve(game).kind)
        hand = game.state.players["A"].zones["hand"]
        self._choose(game, cards=[next(game.state.cards[oid].ref for oid in hand if oid != assault.object_id)])
        self.until(game, lambda g: g.state.phase == "postcombat_main")
        self.cast_for(game, "A", assault)
        self.resolve_top(game)
        self.attack(game, [(attacker, "D")])
        self.assertNotEqual(first.ref, self._queued(game, source).ref)
        self._discard(game)
        self.replay(game, load=True)

        for i, mode in enumerate(("pair", "token", "none", "opponent")):
            with self.subTest(mode=mode):
                game, source = self._scene(SIDAR, 6034150 + i, seat="D" if mode == "opponent" else "A")
                first = self._body(game, "Grizzly Bears" if mode == "none" else "Universal Automaton")
                second = self._body(game, ref="second-knight")
                if mode == "token":
                    first.is_token, first.object_kind = True, "token"
                self._start(game, first, second)
                self.attack(game, [(first, "B"), (second, "C")] if mode == "pair" else [(first, "B")])
                if mode in {"pair", "token"}:
                    self._queued(game, source)
                    self._discard(game)
                else:
                    self.assertEqual(0, self.trigger_count(game, source))
                self.replay(game, load=True)

    def test_sidar_private_draw_discard_replay(self):
        game, source = self._scene(SIDAR, 6034160)
        attacker = self._body(game)
        for oid in tuple(game.state.players["A"].zones["hand"]):
            game.engine.move_card(oid, "library", reason="Arrange an empty hand", log=False)
        drawn = self.add(game.engine, "Plains", zone="library", ref="private-knight-loot")
        self._start(game, attacker)
        game = self.replay(game, load=True)
        self.attack(game, [(attacker, "B")])
        self._queued(game, source)
        self.assertFalse(game.state.players["A"].zones["hand"])
        game = self.replay(game, load=True)
        pending = self.resolve(game)
        self.assertEqual(("choice.apnap", ["A"]), (pending.kind, pending.actors))
        self.assertEqual([drawn.object_id], list(game.state.players["A"].zones["hand"]))
        for principal in ("pilot:B", "pilot:C", "pilot:D", "spectator"):
            packet = game.packet(principal, full=True)
            self.assertIsNone(packet["decision"])
            self.assertNotIn(drawn.ref, json.dumps(packet))
        game = self.replay(game, load=True)
        choice = {"action_id": "choose", "cards": [drawn.ref]}
        for actor, command in (("B", choice), ("A", {**choice, "cards": [attacker.ref]}),
                               ("A", {**choice, "cards": []})):
            assert_rejected_action_preserves_state_hash(self, game, "pilot:" + actor, command)
        scenario.accepted_action(self, game.act, "pilot:A", choice)
        self.assertIsNone(self.resolve(game))
        self.assertEqual("graveyard", game.state.cards[drawn.object_id].zone)
        assert_rejected_action_preserves_state_hash(self, game, "pilot:A", choice)
        self.replay(game, load=True)

    def test_sidar_paid_strike_and_knight_return(self):
        for i, response in enumerate(("return", "remove", "blocked")):
            with self.subTest(response=response):
                game, source = self._scene(SIDAR, 6034170 + i)
                target = self.add(game.engine, "Universal Automaton", zone="graveyard")
                wrong = self.add(game.engine, "Grizzly Bears", zone="graveyard", ref="non-knight")
                other = self.add(game.engine, "Universal Automaton", zone="graveyard", seat="C", ref="other-knight")
                haste = self.add(game.engine, "Fervor")
                bear = self.add(game.engine, "Grizzly Bears", seat="B")
                flyer = self.add(game.engine, "Wind Drake", seat="B")
                crypt = self.add(game.engine, "Tormod's Crypt", seat="B")
                self._start(game, source, target, haste, crypt, mana={"W": 1, "U": 1, "B": 1, "C": 1})
                self.cast_for(game, "A", source)
                self.assertEqual(0, sum(game.state.players["A"].mana_pool.values()))
                self.assertIsNone(self.resolve(game))
                source = game.state.cards[source.object_id]
                self.assertEqual([4, 3], [game.engine._numeric_stat(source.object_id, k) for k in ("power", "toughness")])
                self.assertTrue({"flying", "first strike"} <= set(game.engine._combat_keywords(source)))
                self.attack(game, [(source, "B")])
                self._queued(game, source)
                self._discard(game)
                self.until(game, lambda g: g.state.pending_decision.kind == "combat.blockers")
                assert_rejected_action_preserves_state_hash(
                    self, game, "pilot:B", {"action_id": "block", "blocks": {bear.ref: [source.ref]}},
                )
                blocks = {flyer.ref: [source.ref]} if response == "blocked" else {}
                scenario.accepted_action(self, game.act, "pilot:B", {"action_id": "block", "blocks": blocks})
                if response == "blocked":
                    self.until(game, lambda g: g.state.phase == "postcombat_main")
                    self.assertEqual(40, game.state.players["B"].life)
                    self.assertEqual("graveyard", game.state.cards[flyer.object_id].zone)
                    self.assertEqual(0, game.state.cards[source.object_id].marked_damage)
                    self.assertEqual("graveyard", game.state.cards[target.object_id].zone)
                    self.replay(game, load=True)
                    continue
                self.until(game, lambda g: g.state.pending_decision.kind == "semantic.target")
                self.assertTrue(game.state.combat.first_strike_step)
                self.assertEqual(36, game.state.players["B"].life)
                for targets in ([], [wrong.ref], [other.ref]):
                    assert_rejected_action_preserves_state_hash(
                        self, game, "pilot:A", {"action_id": "choose", "targets": targets},
                    )
                self._choose(game, targets=[target.ref])
                self.assertEqual(source.oracle_id + ":trigger:front:n3", game.state.stack[-1].semantic_key)
                if response == "remove":
                    self.priority(game, "B")
                    actions = game.packet("pilot:B", full=True)["decision"]["ctx"]["legal"]["actions"]
                    exile, = [a for a in actions if a["id"].startswith("activate:" + crypt.ref + ":")]
                    scenario.accepted_action(self, game.act, "pilot:B", {"action_id": exile["id"], "targets": ["A"], "pay": "auto"})
                game = self.replay(game, load=True)
                self.assertIsNone(self.resolve(game))
                self.assertEqual("exile" if response == "remove" else "battlefield", game.state.cards[target.object_id].zone)
                self.assertEqual("graveyard", game.state.cards[other.object_id].zone)
                self.replay(game, load=True)

    def _contract(self, name, event):
        card = self.db.lookup(name, fuzzy=False)
        self.assertEqual(IDS[name], card.oracle_id)
        good, semantics = register_card(self.db, self.registry, name)
        self.assertTrue(good["strict_capability_ready"], good["blockers"])
        programs = tuple(semantics.programs_for_oracle(card.oracle_id))
        pair = [p for p in programs if p.event == event and owner.CAPABILITY in p.capability_dependencies]
        self.assertEqual(["battlefield", "command"], sorted(p.active_zone for p in pair))
        self.assertEqual(pair[0].provenance["source_span"], pair[1].provenance["source_span"])
        self.assertEqual(1, pair[0].provenance["source_span"]["line"])
        self.assertEqual({"static:front:n2", "trigger:front:n3"}, {p.ability_id for p in programs if p not in pair})
        self.assertFalse(owner.pair_blockers(programs))
        for program in pair:
            self.assertTrue(owner.pair_blockers([p for p in programs if p is not program]))
            for field, value in (("active_zone", "hand"), ("event", "spell.copy"), ("trigger_limit", {"count": 1}),
                                 ("effects", []), ("effects", [*program.effects, program.effects[0]]),
                                 ("event_condition", program.event_condition["all"][0]),
                                 ("target_schema", {"zones": ["player"], "count": 1}),
                                 ("provenance", {**program.provenance, "granted_only": True}),
                                 ("coverage", [x for x in program.coverage if x != "intervening_condition"])):
                with self.subTest(zone=program.active_zone, field=field):
                    if field == "trigger_limit":
                        with self.assertRaisesRegex(ValueError, "Trigger limit has a closed versioned field set"):
                            replace(program, trigger_limit=value)
                        # Also check a descriptor corrupted after construction, without modifying the registered program.
                        changed = replace(program)
                        changed.trigger_limit = value
                    else:
                        changed = replace(program, **{field: value})
                    report = bind_semantic_program_runtime(changed, capability_registry=self.registry, profile=PROFILE)
                    self.assertFalse(report["strict"], report)
                    if field == "trigger_limit":
                        for prefix in ("runtime_trigger_limit:invalid:", "runtime_eminence_event:invalid:"):
                            self.assertTrue(any(b.startswith(prefix) for b in report["blockers"]), report)
            for missing in program.capability_dependencies:
                with self.subTest(zone=program.active_zone, missing=missing):
                    deps = [c for c in program.capability_dependencies if c != missing]
                    changed = replace(program, capability_dependencies=deps,
                                      capability_closure=self.registry.closure(deps, profile=PROFILE).to_dict())
                    report = bind_semantic_program_runtime(changed, capability_registry=self.registry, profile=PROFILE)
                    self.assertFalse(report["strict"])
                    self.assertIn("capability:undeclared_runtime_dependency:" + missing, report["blockers"])
        def compile_with(record, registry):
            return compile_oracle_card(record, capability_registry=registry, capability_profile=PROFILE)
        for old, new in (("command zone or on the battlefield", "command zone or in exile"),
                         (" if Edgar " if name == EDGAR else " if Sidar Jabari ", " if another creature ")):
            malformed = replace(card, oracle_text=card.oracle_text.replace(old, new))
            self.assertNotEqual(card.oracle_text, malformed.oracle_text)
            self.assertNotEqual("exact", compile_with(malformed, self.registry).status)
        with patch("quorune.compiler.eminence_event_sources.trigger_node", return_value=None) as skipped:
            self.assertNotEqual("exact", compile_with(card, self.registry).status)
            self.assertTrue(skipped.called)
        from scripts.update_capability_evidence import discover_tests
        from quorune.rules.evidence_storage import read_evidence_document

        evidence = read_evidence_document(ROOT / "platform/capability-evidence-declarations.json")
        discovered = set(discover_tests(ROOT).values())
        for missing in owner.dependencies(event):
            with self.subTest(withdraw=missing):
                raw = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
                row, = [r for r in raw["capabilities"] if r["id"] == missing]
                row.update(status="blocked", blockers=["Withdraw the source event or result"])
                blocked = build_verified_capability_registry(raw, declaration_source=evidence, discovered_test_ids=discovered)
                self.assertIn("status:" + missing + ":blocked", blocked.closure((missing,), profile=PROFILE).blockers)
                self.assertNotEqual("exact", compile_with(card, blocked).status)
                denied, _ = register_card(self.db, blocked, name)
                self.assertFalse(denied["strict_capability_ready"])
        restored = compile_with(card, self.registry)
        self.assertEqual(("exact", ()), (restored.status, restored.material_residuals))

    def _observer(self, name, seed, omit):
        game, source = self._scene(name, seed)
        actor = self._body(game) if name == SIDAR else self.add(game.engine, "Vampire Nighthawk", zone="hand")
        self._start(game, actor, mana={"B": 2, "C": 1})

        def witness():
            if name == SIDAR:
                self.attack(game, [(actor, "B")])
            else:
                self.cast_for(game, "A", actor)

        if omit:
            with patch.object(owner, "matches_occurrence", return_value=False) as skipped:
                witness()
            self.assertTrue(skipped.called)
            self.assertEqual(0, self.trigger_count(game, source))
        else:
            witness()
            self._queued(game, source)
            if name == SIDAR:
                self._discard(game)
            else:
                self.assertIsNone(self.resolve(game))
                self._tokens(game, 1)
            self.replay(game, load=True)

    def test_edgar_omit_restore(self):
        self._contract(EDGAR, owner.CAST)
        for omitted in (True, False):
            self._observer(EDGAR, 6034190, omitted)

    def test_sidar_omit_restore(self):
        self._contract(SIDAR, owner.ATTACK)
        for omitted in (True, False):
            self._observer(SIDAR, 6034191, omitted)
