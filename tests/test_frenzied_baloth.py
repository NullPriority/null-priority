"""Native combat-only permission, whole-card casting and damage boundaries."""

from dataclasses import replace
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.carddb import CardDatabase
from quorune.damage_prevention_permission import (
    COMBAT_UNPREVENTABLE_CAPABILITY,
    UNPREVENTABLE_EVENT,
    decode_static_unpreventability,
)
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.projection import StateProjector
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from quorune.semantic_runtime.damage_permissions import collect_damage_prevention_permissions
from scripts.build_test_database import build_fixture_database


class FrenziedBalothTests(InheritedNativeFixture, unittest.TestCase):
    NAME = "Frenzied Baloth"
    ORACLE = "6a4ef075-9254-4d36-9572-622833fae54e"
    PROFILE = "commander_review"

    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        fallback = ROOT / "tests/fixtures/frenzied-baloth-cards.json"
        fixture = Path(os.environ.get("QUORUNE_BALOTH_FIXTURE", str(fallback)))
        db = Path(cls.temporary.name) / "frenzied-baloth.sqlite3"
        build_fixture_database([fixture], db)
        cls.db = CardDatabase(db)
        cls.registry = load_default_capability_registry()
        commander = "Isamaru, Hound of Konda"
        cls.deck = DeckDefinition("Combat prevention witnesses", [
            DeckEntry(commander, 1, "commander"), DeckEntry("Plains", 30),
        ], [commander])

    def world(self, seed, *, seat="A", zone="battlefield"):
        game = self.session(seed)
        baloth = self.add(game.engine, self.NAME, seat=seat, zone=zone)
        self.assertEqual(self.ORACLE, baloth.oracle_id)
        self.assert_closed(game, baloth)
        secret = self.add(game.engine, "Raging Goblin", seat="D", zone="hand", ref="baloth-d-private")
        return game, baloth, secret

    def start(self, game, *, mana=None):
        game.state.config.semantic_policy = "trusted_only"
        self.prepare(game, mana=mana)
        self.checkpoint(game)

    def current(self, game, card):
        return game.state.cards[card.object_id]

    def send(self, game, seat, command):
        result = game.act("pilot:" + seat, command)
        self.assertTrue(result.ok, result.summary)

    def reject(self, game, seat, command):
        def views():
            projector = StateProjector(self.db, game.state)
            return {actor: projector._snapshot("pilot:" + actor) for actor in "ABCD"}

        state = authoritative_state_hash(game.state)
        original = views()
        result = game.act("pilot:" + seat, command)
        self.assertFalse(result.ok, result.summary)
        self.assertEqual(state, authoritative_state_hash(game.state))
        self.assertEqual(original, views())

    def private_replay(self, game, secret, *, owner="D"):
        for seat in (*"ABCD", "spectator"):
            principal = "pilot:" + seat if seat != "spectator" else seat
            packet = json.dumps(game.packet(principal, full=True))
            if seat != owner:
                self.assertNotIn(json.dumps(secret.ref), packet)
                self.assertNotIn(json.dumps(secret.object_id), packet)
            elif self.current(game, secret).zone == "hand":
                self.assertIn(json.dumps(secret.ref), packet)
        return self.replay(game, load=True)

    def spell(self, game, card):
        return next(item for item in game.state.stack if item.card_object_id == card.object_id)

    def lands(self, game, seat, name, count=1):
        for index in range(count):
            self.add(game.engine, name, seat=seat, ref=f"baloth-{seat}-{name.lower()}-{index}")

    def declaration(self, game, kind, seat, command):
        self.until(game, lambda current: current.state.pending_decision is not None
                   and current.state.pending_decision.kind == "combat." + kind
                   and current.state.pending_decision.actors == [seat])
        self.reject(game, "D" if seat != "D" else "C", command)
        self.send(game, seat, command)

    def declare(self, game, assignments):
        self.declaration(game, "attackers", "A", {
            "action_id": "attack", "attackers": {attacker.ref: seat for attacker, seat in assignments},
        })

    def block(self, game, seat, pairs=()):
        self.declaration(game, "blockers", seat, {
            "action_id": "block", "blocks": {blocker.ref: attacker.ref for blocker, attacker in pairs},
        })

    def finish_combat(self, game):
        self.until(game, lambda current: current.state.phase == "postcombat_main")

    def test_exact_static_shape_and_required_capability_fail_closed(self):
        pinned = self.db.by_oracle_id(self.ORACLE)
        compiled = compile_oracle_card(pinned, capability_registry=self.registry, capability_profile=self.PROFILE)
        self.assertEqual("exact", compiled.status)
        node, = [item for item in compiled.faces[0].nodes if item.event == UNPREVENTABLE_EVENT]
        self.assertEqual("all_combat", decode_static_unpreventability(node.handlers[0]).scope)
        self.assertIn(COMBAT_UNPREVENTABLE_CAPABILITY, node.capability_dependencies)
        changed = replace(pinned, oracle_text=pinned.oracle_text.replace(
            "Combat damage can't be prevented.", "Damage during your turn can't be prevented."))
        self.assertNotEqual("exact", compile_oracle_card(changed,
                            capability_registry=self.registry, capability_profile=self.PROFILE).status)

        game, baloth, _ = self.world(61512040)
        program, = [row for row in game.engine.semantics.programs_for_oracle(baloth.oracle_id)
                    if row.event == UNPREVENTABLE_EVENT]
        deps = tuple(value for value in program.capability_dependencies if value != COMBAT_UNPREVENTABLE_CAPABILITY)
        changed = replace(program, capability_dependencies=deps,
                          capability_closure=self.registry.closure(deps, profile=self.PROFILE).to_dict())
        result = bind_semantic_program_runtime(changed, capability_registry=self.registry, profile=self.PROFILE)
        self.assertFalse(result["strict"])
        self.assertIn("capability:undeclared_runtime_dependency:" + COMBAT_UNPREVENTABLE_CAPABILITY,
                      result["blockers"])

    def test_actual_baloth_survives_dismiss_and_haste_tramples_through_third_seat_fog(self):
        game, baloth, secret = self.world(61512041, zone="hand")
        dismiss = self.add(game.engine, "Dismiss", seat="B", zone="hand")
        drawn = self.add(game.engine, "Forest", seat="B", zone="library", ref="baloth-b-private-draw")
        fog = self.add(game.engine, "Fog", seat="D", zone="hand")
        blocker = self.add(game.engine, "Llanowar Elves", seat="B")
        current_ally = self.add(game.engine, "Grizzly Bears")
        self.lands(game, "D", "Forest")
        game.state.players["B"].mana_pool.update({"C": 2, "U": 2})
        self.start(game, mana={"G": 2})
        self.assertFalse(collect_damage_prevention_permissions(game.engine).all_combat_damage)
        self.cast_for(game, "A", baloth)
        self.cast_for(game, "B", dismiss, [self.spell(game, baloth).ref])
        self.resolve_top(game)
        self.assertEqual(("stack", "hand"), (self.current(game, baloth).zone, self.current(game, drawn).zone))
        game = self.private_replay(game, drawn, owner="B")
        self.settle(game)
        self.assertTrue(collect_damage_prevention_permissions(game.engine).all_combat_damage)
        self.assertIn("haste", game.engine._combat_keywords(self.current(game, baloth)))
        self.assertIn("trample", game.engine._combat_keywords(self.current(game, baloth)))

        self.declare(game, ((baloth, "B"), (current_ally, "C")))
        self.block(game, "B", ((blocker, baloth),))
        self.cast_for(game, "D", fog)
        self.settle(game)
        self.until(game, lambda current: current.state.pending_decision.kind == "combat.damage"
                   or current.state.phase == "postcombat_main")
        if game.state.pending_decision.kind == "combat.damage":
            seat, = game.state.pending_decision.actors
            self.assertEqual("A", seat)
            entries = [{"source": baloth.ref, "target": "B", "amount": 3},
                       {"source": current_ally.ref, "target": "C", "amount": 2}]
            self.reject(game, seat, {"a": "dmg", "assignments": entries})
            entries[0]["amount"] = 2
            entries.append({"source": baloth.ref, "target": blocker.ref, "amount": 1})
            self.send(game, seat, {"a": "dmg", "assignments": entries})
        self.finish_combat(game)
        self.assertEqual((38, 38, 40), tuple(game.state.players[seat].life for seat in "BCD"))
        self.assertEqual(("graveyard", 1), (self.current(game, blocker).zone, self.current(game, baloth).marked_damage))
        self.private_replay(game, secret)

    def test_other_seat_global_scope_and_source_departure_restore_protection(self):
        for departed in (False, True):
            with self.subTest(departed=departed):
                game, baloth, secret = self.world(61512050 + int(departed), seat="C")
                attacker = self.add(game.engine, "Raging Goblin")
                blocker = self.add(game.engine, "Burrenton Forge-Tender", seat="B")
                escape = self.add(game.engine, "Unsummon", seat="D", zone="hand")
                probe = self.add(game.engine, "Shock", zone="hand")
                self.lands(game, "D", "Island")
                self.assert_closed(game, blocker)
                self.start(game, mana={"R": 1})
                self.priority(game, "A")
                attack_spell = self.action(game, "A", probe)
                self.assertNotIn(blocker.ref, attack_spell["target_schema"]["legal_refs"])
                self.reject(game, "A", {"action_id": attack_spell["id"], "targets": [blocker.ref], "pay": "auto"})
                self.declare(game, ((attacker, "B"),))
                self.block(game, "B", ((blocker, attacker),))
                if departed:
                    self.cast_for(game, "D", escape, [baloth.ref])
                    self.settle(game)
                    self.assertEqual("hand", self.current(game, baloth).zone)
                self.assertEqual(not departed, collect_damage_prevention_permissions(game.engine).all_combat_damage)
                game = self.private_replay(game, secret)
                self.finish_combat(game)
                self.assertEqual(("graveyard", "battlefield" if departed else "graveyard"),
                                 (self.current(game, attacker).zone, self.current(game, blocker).zone))
                self.assertEqual((40, 40, 40), tuple(game.state.players[seat].life for seat in "BCD"))
                self.private_replay(game, secret)

    def test_noncombat_shield_and_combat_redirection_and_shield_aftermath(self):
        game, baloth, secret = self.world(61512061, seat="D")
        bear = self.add(game.engine, "Grizzly Bears")
        another = self.add(game.engine, "Grizzly Bears", ref="baloth-other-combat")
        body = self.add(game.engine, "Hill Giant", seat="B")
        boon = self.add(game.engine, "Boon of Safety", seat="B", zone="hand")
        redirect = self.add(game.engine, "Gideon's Sacrifice", seat="B", zone="hand")
        prevent = self.add(game.engine, "Mending Hands", seat="C", zone="hand")
        shock = self.add(game.engine, "Shock", zone="hand")
        self.lands(game, "A", "Mountain")
        self.lands(game, "B", "Plains", 2)
        self.lands(game, "C", "Plains")
        self.start(game)

        self.cast_for(game, "C", prevent, ["C"])
        self.settle(game)

        self.cast_for(game, "B", boon, [body.ref])
        pending = self.resolve(game)
        self.assertEqual(("semantic.choice", ["B"]), (pending.kind, pending.actors))
        refs = pending.payload_by_actor["B"]["legal_actions"][0]["choice_schema"]["legal_refs"]
        self.assertEqual(1, len(refs))
        self.send(game, "B", {"action_id": "choose", "cards": {"top": refs, "bottom": []}})
        self.settle(game)
        self.assertEqual(1, self.current(game, body).counters["shield"])

        self.declare(game, ((bear, "B"), (another, "C")))
        self.block(game, "B")
        self.assertEqual("combat", game.state.phase)
        self.cast_for(game, "A", shock, ["C"])
        self.settle(game)
        self.assertEqual(40, game.state.players["C"].life)
        shield, = [item for item in game.state.damage_prevention_shields if item.subject.ref == "C"]
        self.assertEqual(2, shield.remaining)
        self.cast_for(game, "B", redirect)
        pending = self.resolve(game)
        self.assertEqual(("semantic.choice", ["B"]), (pending.kind, pending.actors))
        self.reject(game, "C", {"action_id": "choose", "objects": [body.ref]})
        self.reject(game, "B", {"action_id": "choose", "objects": [baloth.ref]})
        game = self.private_replay(game, secret)
        self.send(game, "B", {"action_id": "choose", "objects": [body.ref]})
        self.settle(game)
        self.finish_combat(game)
        self.assertEqual((40, "battlefield", 2, 0), (game.state.players["B"].life,
                         self.current(game, body).zone, self.current(game, body).marked_damage,
                         self.current(game, body).counters.get("shield", 0)))
        self.assertEqual(38, game.state.players["C"].life)
        retained, = [item for item in game.state.damage_prevention_shields if item.subject.ref == "C"]
        self.assertEqual(2, retained.remaining)
        self.private_replay(game, secret)

    def test_living_controller_only_protects_creatures_and_counter_additions_still_run(self):
        game, baloth, secret = self.world(61512071)
        first = self.add(game.engine, "Grizzly Bears", zone="hand", ref="baloth-first-bear")
        second = self.add(game.engine, "Grizzly Bears", zone="hand", ref="baloth-second-bear")
        private_draw = self.add(game.engine, "Forest", seat="B", zone="library", ref="baloth-b-dismiss-draw")
        dismiss = self.add(game.engine, "Dismiss", seat="B", zone="hand", ref="baloth-b-dismiss")
        later_dismiss = self.add(game.engine, "Dismiss", seat="C", zone="hand", ref="baloth-c-dismiss")
        b_counter = self.add(game.engine, "Counterspell", seat="B", zone="hand", ref="baloth-b-counter")
        c_counter = self.add(game.engine, "Counterspell", seat="C", zone="hand", ref="baloth-c-counter")
        shock = self.add(game.engine, "Shock", zone="hand")
        rival = self.add(game.engine, "Ambush Viper", seat="B", zone="hand")
        bounce = self.add(game.engine, "Unsummon", seat="C", zone="hand")
        game.state.players["B"].mana_pool.update({"C": 3, "U": 4, "G": 1})
        game.state.players["C"].mana_pool.update({"C": 2, "U": 5})
        self.start(game, mana={"C": 2, "G": 2, "R": 1})

        self.cast_for(game, "A", first, reserve={"G": 1, "R": 1})
        self.cast_for(game, "B", dismiss, [self.spell(game, first).ref], reserve={"U": 2, "G": 1})
        self.resolve_top(game)
        self.assertEqual(("stack", "hand"), (self.current(game, first).zone, self.current(game, private_draw).zone))
        game = self.private_replay(game, private_draw, owner="B")
        self.settle(game)
        self.assertEqual("battlefield", self.current(game, first).zone)

        self.cast_for(game, "A", shock, ["B"])
        self.cast_for(game, "B", b_counter, [self.spell(game, shock).ref], reserve={"G": 1})
        self.settle(game)
        self.assertEqual(("graveyard", 40), (self.current(game, shock).zone, game.state.players["B"].life))
        self.cast_for(game, "B", rival)
        self.cast_for(game, "C", c_counter, [self.spell(game, rival).ref])
        self.settle(game)
        self.assertEqual("graveyard", self.current(game, rival).zone)

        self.cast_for(game, "A", second)
        self.cast_for(game, "C", later_dismiss, [self.spell(game, second).ref], reserve={"U": 1})
        self.cast_for(game, "C", bounce, [baloth.ref])
        self.resolve_top(game)
        self.assertEqual("hand", self.current(game, baloth).zone)
        c_hand = len(game.state.players["C"].zones["hand"])
        self.settle(game)
        self.assertEqual(("graveyard", c_hand + 1),
                         (self.current(game, second).zone, len(game.state.players["C"].zones["hand"])))
        self.private_replay(game, secret)
