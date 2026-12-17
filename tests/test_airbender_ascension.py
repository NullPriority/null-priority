"""Native Airbend announcements and original-source quest counter blink."""

from dataclasses import replace
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.attachments import attach_objects
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.projection import StateProjector
from quorune.record import authoritative_state_hash
from quorune.rules.airbend import AIRBEND_EVENT, current_airbend_cast_permission
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.linked_exile_return_shapes import COUNTER_END_STEP_BLINK_CAPABILITY
from quorune.engine import TURN_STEPS
from scripts.build_test_database import build_fixture_database


class AirbenderAscensionTests(InheritedNativeFixture, unittest.TestCase):
    NAME = "Airbender Ascension"
    ORACLE = "c4d2fdf9-637d-4e97-ae33-45f2d27bf8cd"
    PROFILE = "commander_review"

    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        fallback = ROOT / "tests/fixtures/airbender-ascension-cards.json"
        fixture = Path(os.environ.get("QUORUNE_AIRBENDER_FIXTURE", str(fallback)))
        database = Path(cls.temporary.name) / "airbender-ascension.sqlite3"
        build_fixture_database([fixture, ROOT / "tests/fixtures/precons-finish-cards.json"], database)
        cls.db = CardDatabase(database)
        cls.registry = load_default_capability_registry()
        commander = "Isamaru, Hound of Konda"
        cls.deck = DeckDefinition("Airbend witnesses", [DeckEntry(commander, 1, "commander"),
                                  DeckEntry("Plains", 30)], [commander])

    def world(self, seed, *, count=None, seat="A"):
        game = self.session(seed)
        source = self.add(game.engine, self.NAME, seat=seat, zone="hand" if count is None else "battlefield")
        self.assertEqual(self.ORACLE, source.oracle_id)
        self.assert_closed(game, source)
        if count:
            source.counters["quest"] = count
        secret = self.add(game.engine, "Raging Goblin", seat="D", zone="hand", ref="airbend-d-private-card")
        return game, source, secret

    def ready(self, game, *, mana=None, active="A", postcombat=False):
        game.state.config.semantic_policy = "trusted_only"
        self.prepare(game, mana=mana or {}, active=active, actor=active)
        if postcombat:
            game.engine.permissions.invalidate_current()
            game.state.pending_decision = None
            game.state.phase, game.state.step = ("postcombat_main", "main")
            game.state.phase_index = TURN_STEPS.index(("postcombat_main", "main"))
            game.engine._grant_priority(active)
            game.engine.pump()
        self.checkpoint(game)

    def current(self, game, card):
        return game.state.cards[card.object_id]

    def send(self, game, actor, command):
        result = game.act("pilot:" + actor, command)
        self.assertTrue(result.ok, result.summary)
        return result

    def reject(self, game, actor, command):
        def views():
            projector = StateProjector(self.db, game.state)
            return {seat: projector._snapshot("pilot:" + seat) for seat in "ABCD"}

        before = authoritative_state_hash(game.state)
        visible = views()
        result = game.act("pilot:" + actor, command)
        self.assertFalse(result.ok, result.summary)
        self.assertEqual(before, authoritative_state_hash(game.state))
        self.assertEqual(visible, views())

    def private(self, game, secret, *, actor=None):
        for seat in (*"ABCD", "spectator"):
            principal = "pilot:" + seat if seat != "spectator" else seat
            packet = game.packet(principal, full=True)
            rendered = json.dumps(packet)
            self.assertEqual(seat == "D", json.dumps(secret.ref) in rendered)
            if seat != "D":
                self.assertNotIn(json.dumps(secret.object_id), rendered)
            if actor is not None and seat != actor:
                self.assertIsNone(packet["decision"])

    def choice(self, game, actor):
        self.assertEqual("semantic.target", game.state.pending_decision.kind)
        self.assertEqual([actor], game.state.pending_decision.actors)
        decision = game.packet("pilot:" + actor, full=True)["decision"]
        choose, = [row for row in decision["legal_actions"] if row["id"] == "choose"]
        return choose["target_schema"]

    def choose(self, game, actor, *chosen):
        self.choice(game, actor)
        self.send(game, actor, {"action_id": "choose", "targets": [card.ref for card in chosen]})

    def enter(self, game, source):
        self.cast_for(game, "A", source)
        decision = self.resolve(game)
        self.assertEqual("semantic.target", decision.kind)
        return self.choice(game, "A")

    def end_step(self, game, seat):
        self.until(game, lambda current: current.state.active_player == seat and current.state.step == "end_step")

    def airbends(self, game):
        return [row for row in game.state.events if row.code == AIRBEND_EVENT]

    def tokens(self, game, seat):
        return [card for card in game.state.cards.values()
                if card.is_token and card.controller == seat and card.zone == "battlefield"]

    def replay_state(self, game, secret, *, actor=None):
        self.private(game, secret, actor=actor)
        return self.replay(game, load=True)

    def test_optional_owner_cast_exile_pair(self):
        from quorune.rules.owner_cast_exile import OWNER_CAPABILITY, owner_permission

        oracle = "7e7d7f4d-2c22-4803-ba5e-5eb653c25b5e"
        self.assert_requires_capability(oracle, OWNER_CAPABILITY)
        card = self.db.by_oracle_id(oracle)
        for change in ("you may cast", "its owner may play", "its controller may cast"):
            altered = replace(card, oracle_text=card.oracle_text.replace("its owner may cast", change))
            ir = compile_oracle_card(altered, capability_registry=self.registry, capability_profile=self.PROFILE)
            self.assertNotEqual("exact", ir.status)
        game = self.session(41327)
        source = self.add(game.engine, card.name, zone="hand")
        self.assert_closed(game, source)
        target = self.add(game.engine, "Ambush Viper", seat="B")
        secret = self.add(game.engine, "Raging Goblin", seat="D", zone="hand")
        game.state.players["B"].mana_pool.update({"G": 1, "C": 1})
        self.ready(game, mana={"C": 3, "W": 2})
        self.enter(game, source)
        self.reject(game, "B", {"action_id": "choose", "targets": [target.ref]})
        self.choose(game, "A", target)
        self.settle(game)
        game = self.replay_state(game, secret)
        target = self.current(game, target)
        self.assertTrue(owner_permission(target, "B"))
        self.assertFalse(owner_permission(target, "A"))
        self.assertFalse(self.airbends(game))
        command = {"action_id": "cast:" + target.ref, "pay": "auto"}
        self.priority(game, "A")
        self.reject(game, "A", command)
        self.priority(game, "B")
        self.reject(game, "B", {**command, "cost_option": "airbend"})
        before = sum(obj.zone == "hand" and obj.owner == "A" for obj in game.state.cards.values())
        self.send(game, "B", command)
        self.settle(game)
        self.assertEqual(before + 1, sum(obj.zone == "hand" and obj.owner == "A" for obj in game.state.cards.values()))
        self.assertEqual("battlefield", self.current(game, target).zone)
        self.assertFalse(owner_permission(self.current(game, target), "B"))
        self.assertEqual(0, game.state.players["B"].mana_pool.get("G", 0))
        self.replay_state(game, secret)

    def test_owner_cast_declined_target(self):
        game = self.session(41328)
        source = self.add(game.engine, "Aerial Extortionist", zone="hand")
        self.ready(game, mana={"C": 3, "W": 2})
        self.enter(game, source)
        self.choose(game, "A")
        self.settle(game)
        self.assertEqual("battlefield", self.current(game, source).zone)
        self.replay(game, load=True)

    def test_exact_three_clauses_and_changed_threshold_unverified(self):
        card = self.db.by_oracle_id(self.ORACLE)
        ir = compile_oracle_card(card, capability_registry=self.registry, capability_profile=self.PROFILE)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        entry, counter, blink = ir.faces[0].nodes
        self.assertEqual(("permanent.enter.self", "creature.enter", "step.begin"),
                         (entry.event, counter.event, blink.event))
        self.assertIn(COUNTER_END_STEP_BLINK_CAPABILITY, blink.capability_dependencies)
        for old, new in (("four or more", "five or more"), ("your end step", "each end step"),
                         ("airbend up to one target creature", "airbend up to one target artifact")):
            with self.subTest(old=old):
                mutated = replace(card, oracle_text=card.oracle_text.replace(old, new))
                proof = compile_oracle_card(mutated, capability_registry=self.registry, capability_profile=self.PROFILE)
                self.assertNotEqual("exact", proof.status)

    def test_glider_staff_same_airbend_scope_and_actual_paid_equip(self):
        ascension = self.db.by_oracle_id(self.ORACLE)
        glider = self.db.by_oracle_id("823006a8-098c-457a-8546-77ae2457c459")
        programs = [compile_oracle_card(record, capability_registry=self.registry, capability_profile=self.PROFILE)
                    for record in (ascension, glider)]
        self.assertTrue(all(program.status == "exact" for program in programs))
        first, second = (next(node for node in program.faces[0].nodes if node.event == "permanent.enter.self")
                         for program in programs)
        for field in ("event", "active_zone", "effects", "event_condition", "target_schema", "capability_dependencies"):
            self.assertEqual(getattr(first, field), getattr(second, field))
        self.assertEqual(5, len(self.db.rulings(glider)))
        self.assertLess({ruling.comment for ruling in self.db.rulings(glider)},
                        {ruling.comment for ruling in self.db.rulings(ascension)})

        game = self.session(6831016)
        source = self.add(game.engine, "Glider Staff", zone="hand")
        self.assertEqual(glider.oracle_id, source.oracle_id)
        self.assert_closed(game, source)
        first_body = self.add(game.engine, "Grizzly Bears")
        second_body = self.add(game.engine, "Grizzly Bears", ref="glider-second-creature")
        target = self.add(game.engine, "Ambush Viper", seat="B")
        secret = self.add(game.engine, "Raging Goblin", seat="D", zone="hand", ref="glider-d-private-card")
        game.state.players["B"].mana_pool["C"] = 2
        self.ready(game, mana={"C": 6, "W": 1})
        offered = self.enter(game, source)
        self.assertEqual({first_body.ref, second_body.ref, target.ref}, set(offered["legal_refs"]))
        self.reject(game, "B", {"action_id": "choose", "targets": [target.ref]})
        game = self.replay_state(game, secret, actor="A")
        self.choose(game, "A", target)
        self.settle(game)
        target = self.current(game, target)
        self.assertEqual("exile", target.zone)
        self.assertIsNotNone(current_airbend_cast_permission(target, "B"))
        self.assertIsNone(current_airbend_cast_permission(target, "A"))
        self.priority(game, "A")
        recast = {"action_id": "cast:" + target.ref, "cost_option": "airbend", "pay": "auto"}
        self.reject(game, "A", recast)
        self.priority(game, "B")
        self.send(game, "B", recast)
        self.settle(game)
        self.assertEqual(("battlefield", "B", 0),
                         (self.current(game, target).zone, self.current(game, target).controller,
                          game.state.players["B"].mana_pool.get("C", 0)))

        self.priority(game, "A")
        equipped = self.current(game, source)
        ability, = game.engine._activated_abilities(equipped)
        command = {"action_id": f"activate:{equipped.ref}:{ability.ability_id}", "pay": "auto"}
        self.reject(game, "A", {**command, "targets": [target.ref]})
        for index, body in enumerate((first_body, second_body)):
            self.priority(game, "A")
            self.send(game, "A", {**command, "targets": [body.ref]})
            self.settle(game)
            expected = 2 if index == 0 else 0
            self.assertEqual(expected, game.state.players["A"].mana_pool.get("C", 0))
            self.assertEqual(body.object_id, self.current(game, equipped).attached_to)
            for examined in (first_body, second_body):
                bonus = int(examined.object_id == body.object_id)
                current = self.current(game, examined)
                self.assertEqual((2 + bonus, 2 + bonus),
                                 tuple(game.engine._numeric_stat(current.object_id, stat) for stat in ("power", "toughness")))
                self.assertEqual(bool(bonus), "flying" in game.engine._combat_keywords(current))
        self.replay_state(game, secret)

    def test_native_entry_all_seats_and_owners_optional_kicker(self):
        game, source, secret = self.world(6831001)
        target = self.add(game.engine, "Kavu Titan", seat="B")
        rival = self.add(game.engine, "Grizzly Bears", seat="C")
        friend = self.add(game.engine, "Grizzly Bears", ref="ascension-friend")
        land = self.add(game.engine, "Plains")
        resources = [self.add(game.engine, "Forest", seat="B", ref=f"b-kicker-{number}") for number in range(5)]
        self.ready(game, mana={"C": 1, "W": 1})
        schema = self.enter(game, source)
        self.assertEqual({target.ref, rival.ref, friend.ref}, set(schema["legal_refs"]))
        for actor, refs in (("B", [target.ref]), ("C", [target.ref]), ("A", [land.ref]), ("A", [friend.ref, target.ref])):
            self.reject(game, actor, {"action_id": "choose", "targets": refs})
        game = self.replay_state(game, secret, actor="A")
        self.choose(game, "A", target)
        self.settle(game)
        exiled = self.current(game, target)
        self.assertEqual("exile", exiled.zone)
        self.assertEqual([target.ref], self.airbends(game)[0].details["objects"])
        self.assertIsNone(current_airbend_cast_permission(exiled, "A"))
        self.assertIsNotNone(current_airbend_cast_permission(exiled, "B"))
        self.priority(game, "B")
        command = {"action_id": "cast:" + exiled.ref, "cost_option": "airbend", "pay": "auto"}
        self.reject(game, "B", command)
        self.until(game, lambda row: row.state.active_player == "B" and row.state.phase == "precombat_main")
        self.priority(game, "B")
        offered = self.action(game, "B", exiled)
        options = {option["id"]: option for option in offered["cost_options"]}
        self.assertEqual({"airbend", "kicked"}, set(options))
        option = options["airbend"]
        self.assertEqual("alternate", option["kind"])
        self.assertEqual({"GENERIC": 2}, {key: amount for key, amount in option["requirements"].items() if amount})
        self.reject(game, "B", {**command, "cost_option": "normal"})
        self.assertEqual({"GENERIC": 4, "G": 1},
                         {key: amount for key, amount in options["kicked"]["requirements"].items() if amount})
        self.send(game, "B", {**command, "cost_option": "kicked"})
        self.settle(game)
        returned = self.current(game, target)
        self.assertEqual(("battlefield", "B", {"+1/+1": 3}), (returned.zone, returned.controller, returned.counters))
        self.assertTrue(all(self.current(game, land).tapped for land in resources))
        self.assertFalse(self.current(game, source).counters)
        self.replay_state(game, secret)

    def test_airbend_zero_stale_and_token_have_distinct_results(self):
        for branch in ("empty", "stale", "token"):
            with self.subTest(branch=branch):
                game, source, secret = self.world(6831100 + len(branch))
                rival = self.add(game.engine, "Grizzly Bears", seat="C")
                bounce = self.add(game.engine, "Unsummon", seat="B", zone="hand")
                alarm = self.add(game.engine, "Raise the Alarm", seat="C", zone="hand")
                game.state.players["B"].mana_pool["U"] = 1
                game.state.players["C"].mana_pool.update({"C": 1, "W": 1})
                self.ready(game, mana={"C": 1, "W": 1})
                if branch == "token":
                    self.cast_for(game, "C", alarm)
                    self.settle(game)
                    token, sibling = self.tokens(game, "C")
                self.enter(game, source)
                if branch == "empty":
                    self.choose(game, "A")
                else:
                    self.choose(game, "A", rival if branch == "stale" else token)
                if branch == "stale":
                    self.cast_for(game, "B", bounce, [rival.ref])
                self.settle(game)
                if branch == "token":
                    self.assertEqual([token.ref], self.airbends(game)[0].details["objects"])
                    self.assertEqual([sibling.object_id], [card.object_id for card in self.tokens(game, "C")])
                    ceased = game.state.cards.get(token.object_id)
                    self.assertTrue(ceased is None or ceased.zone not in {"battlefield", "exile"})
                else:
                    self.assertFalse(self.airbends(game))
                    self.assertEqual("hand" if branch == "stale" else "battlefield", self.current(game, rival).zone)
                self.assertFalse(self.current(game, source).counters)
                self.replay_state(game, secret)

    def test_airbend_x_zero_and_mandatory_additional_sacrifice(self):
        for name in ("Stonecoil Serpent", "Demon of Catastrophes"):
            with self.subTest(name=name):
                game, source, secret = self.world(6831150 + len(name))
                target = self.add(game.engine, name)
                spare = self.add(game.engine, "Grizzly Bears")
                if name == "Stonecoil Serpent":
                    target.counters["+1/+1"] = 2
                self.ready(game, mana={"C": 3, "W": 1})
                self.enter(game, source)
                self.choose(game, "A", target)
                self.settle(game)
                target = self.current(game, target)
                self.assertEqual("exile", target.zone)
                self.priority(game, "A")
                command = {"action_id": "cast:" + target.ref, "cost_option": "airbend", "pay": "auto"}
                if name == "Stonecoil Serpent":
                    self.reject(game, "A", {**command, "x": 1})
                    self.send(game, "A", {**command, "x": 0})
                    self.assertEqual(0, game.state.stack[-1].context.get("x", 0))
                    self.settle(game)
                    self.assertEqual("graveyard", self.current(game, target).zone)
                else:
                    self.reject(game, "A", command)
                    self.send(game, "A", {**command, "sacrifice_cards": [spare.ref]})
                    self.settle(game)
                    self.assertEqual("graveyard", self.current(game, spare).zone)
                    self.assertEqual("battlefield", self.current(game, target).zone)
                    self.assertEqual(1, self.current(game, source).counters["quest"])
                self.assertEqual(0, game.state.players["A"].mana_pool.get("C", 0))
                self.replay_state(game, secret)

    def test_airbend_creature_lands_use_earthbend_return_and_cannot_be_played(self):
        for earthbent in (False, True):
            with self.subTest(earthbent=earthbent):
                game, source, secret = self.world(6831160 + int(earthbent))
                land = self.add(game.engine, "Forest" if earthbent else "Dryad Arbor")
                lesson = self.add(game.engine, "Earthbending Lesson", zone="hand")
                self.ready(game, mana={"C": 7, "G": 1, "W": 1})
                if earthbent:
                    self.cast_for(game, "A", lesson, [land.ref], reserve={"W": 1})
                    self.settle(game)
                original = self.current(game, land).logical_object_id
                schema = self.enter(game, source)
                self.assertIn(land.ref, schema["legal_refs"])
                self.choose(game, "A", land)
                self.settle(game)
                moved = self.current(game, land)
                self.assertNotEqual(original, moved.logical_object_id)
                if earthbent:
                    self.assertEqual(("battlefield", "A", True, {}), (moved.zone, moved.controller, moved.tapped, moved.counters))
                    self.assertIsNone(current_airbend_cast_permission(moved, "A"))
                else:
                    self.assertEqual("exile", moved.zone)
                    self.reject(game, "A", {"action_id": "play-land:" + moved.ref})
                    self.reject(game, "A", {"action_id": "cast:" + moved.ref, "cost_option": "airbend", "pay": "auto"})
                self.replay_state(game, secret)

    def test_controlled_entry_counts_and_blink_returns_original_under_owner(self):
        game, source, secret = self.world(6831201, count=2, seat="B")
        game.engine.change_control(source.object_id, "A")
        owned_by_b = self.add(game.engine, "Grizzly Bears", seat="B", ref="ascension-borrowed")
        owned_by_b.counters["+1/+1"] = 1
        game.engine.change_control(owned_by_b.object_id, "A")
        aura = self.add(game.engine, "Pacifism", seat="C")
        equipment = self.add(game.engine, "Bonesplitter")
        for attachment in (aura, equipment):
            attach_objects(game.state.cards, attachment, owned_by_b,
                           source_timestamp=attachment.zone_timestamp, players=game.state.players)
        alarm = self.add(game.engine, "Raise the Alarm", zone="hand")
        opposing = self.add(game.engine, "Raise the Alarm", seat="B", zone="hand", ref="b-opposing-alarm")
        stranger = self.add(game.engine, "Grizzly Bears", seat="C", ref="c-non-target")
        game.state.players["B"].mana_pool.update({"C": 1, "W": 1})
        self.ready(game, mana={"C": 1, "W": 1}, postcombat=True)
        self.cast_for(game, "B", opposing)
        self.settle(game)
        self.assertEqual(2, self.current(game, source).counters["quest"])
        self.cast_for(game, "A", alarm)
        self.resolve_top(game)
        decision = game.state.pending_decision
        if decision.kind == "trigger.order":
            actor, = decision.actors
            triggers = decision.payload_by_actor[actor]["triggers"]
            self.assertEqual(("A", 2), (actor, len(triggers)))
            self.send(game, actor, {"action_id": "order", "triggers": [trigger["id"] for trigger in triggers]})
        self.assertEqual(2, len(game.state.stack))
        self.settle(game)
        self.assertEqual(4, self.current(game, source).counters["quest"])
        self.end_step(game, "A")
        approved = self.choice(game, "A")
        self.assertEqual({owned_by_b.ref, *(card.ref for card in self.tokens(game, "A"))}, set(approved["legal_refs"]))
        self.reject(game, "A", {"action_id": "choose", "targets": [stranger.ref]})
        self.reject(game, "D", {"action_id": "choose", "targets": [owned_by_b.ref]})
        game = self.replay_state(game, secret, actor="A")
        original_id = self.current(game, owned_by_b).logical_object_id
        self.choose(game, "A", self.current(game, owned_by_b))
        self.settle(game)
        moved = self.current(game, owned_by_b)
        self.assertEqual(("battlefield", "B", {}), (moved.zone, moved.controller, moved.counters))
        self.assertNotEqual(original_id, moved.logical_object_id)
        self.assertEqual("graveyard", self.current(game, aura).zone)
        self.assertIn(aura.object_id, game.state.players["C"].zones["graveyard"])
        self.assertEqual("battlefield", self.current(game, equipment).zone)
        self.assertIsNone(self.current(game, equipment).attached_to)
        self.assertEqual(4, self.current(game, source).counters["quest"])
        self.replay_state(game, secret)

    def test_end_step_threshold_is_checked_on_both_sides_of_target_announcement(self):
        for branch, count in (("short", 3), ("other-turn", 4), ("removed", 4),
                              ("source-departs", 4), ("removed-then-departs", 4)):
            with self.subTest(branch=branch):
                game, source, secret = self.world(6831300 + len(branch), count=count)
                target = self.add(game.engine, "Grizzly Bears")
                remover = self.add(game.engine, "Vampire Hexmage", seat="B")
                disenchant = self.add(game.engine, "Disenchant", seat="C", zone="hand")
                for number in range(2):
                    self.add(game.engine, "Plains", seat="C", ref=f"c-blink-response-{number}")
                active = "B" if branch == "other-turn" else "A"
                self.ready(game, active=active, postcombat=True)
                self.end_step(game, active)
                original = self.current(game, target).logical_object_id
                if branch in {"short", "other-turn"}:
                    self.assertEqual("priority", game.state.pending_decision.kind)
                    self.assertFalse(game.state.stack)
                else:
                    self.choose(game, "A", target)
                    if branch in {"removed", "removed-then-departs"}:
                        self.priority(game, "B")
                        ability, = game.engine._activated_abilities(remover)
                        self.send(game, "B", {"action_id": f"activate:{remover.ref}:{ability.ability_id}",
                                              "targets": [source.ref], "pay": "auto"})
                        self.resolve_top(game)
                        self.assertFalse(self.current(game, source).counters)
                    if branch in {"source-departs", "removed-then-departs"}:
                        self.cast_for(game, "C", disenchant, [source.ref])
                        self.resolve_top(game)
                        self.assertEqual("graveyard", self.current(game, source).zone)
                    game = self.replay_state(game, secret)
                    self.settle(game)
                current = self.current(game, target)
                self.assertEqual("battlefield", current.zone)
                self.assertEqual(branch != "source-departs", original == current.logical_object_id)
                self.replay_state(game, secret)

    def test_end_step_token_zero_and_changed_controller(self):
        for branch in ("empty", "token", "stolen"):
            with self.subTest(branch=branch):
                game, source, secret = self.world(6831400 + len(branch), count=4)
                target = self.add(game.engine, "Grizzly Bears")
                opponent_steal = self.add(game.engine, "Act of Aggression", seat="B", zone="hand")
                own_alarm = self.add(game.engine, "Raise the Alarm", zone="hand")
                for number in range(5):
                    self.add(game.engine, "Mountain", seat="B", ref=f"b-pending-blink-control-{number}")
                self.ready(game, mana={"C": 1, "W": 1}, postcombat=True)
                if branch == "token":
                    self.cast_for(game, "A", own_alarm)
                    self.finish_new_soldiers(game)
                    token, sibling = self.tokens(game, "A")
                    target = token
                self.end_step(game, "A")
                self.choose(game, "A", *((target,) if branch != "empty" else ()))
                original = self.current(game, target).logical_object_id
                if branch == "stolen":
                    self.priority(game, "B")
                    response = self.action(game, "B", opponent_steal)
                    mana_only, = [option for option in response["cost_options"] if not option.get("additional_life")]
                    self.send(game, "B", {"action_id": response["id"], "cost_option": mana_only["id"],
                                          "targets": [target.ref], "pay": "auto"})
                self.settle(game)
                if branch == "token":
                    self.assertEqual([sibling.object_id], [card.object_id for card in self.tokens(game, "A")])
                else:
                    self.assertEqual(original, self.current(game, target).logical_object_id)
                    self.assertEqual("B" if branch == "stolen" else "A", self.current(game, target).controller)
                self.replay_state(game, secret)

    def finish_new_soldiers(self, game):
        decision = self.resolve(game)
        if decision is not None:
            self.assertEqual("trigger.order", decision.kind)
            actor, = decision.actors
            ids = [row["id"] for row in decision.payload_by_actor[actor]["triggers"]]
            self.send(game, actor, {"action_id": "order", "triggers": ids})
        self.settle(game)
