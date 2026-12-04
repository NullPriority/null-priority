"""Native independent graveyard targets and simultaneous chosen creature entry."""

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
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.projection import StateProjector
from quorune.record import authoritative_state_hash
from quorune.replacement.immutable import FrozenMap
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.opponent_graveyard_trigger_return import CAPABILITY, opponent_graveyard_target_schema
from scripts.build_test_database import build_fixture_database


class SepulchralPrimordialTests(InheritedNativeFixture, unittest.TestCase):
    NAME = "Sepulchral Primordial"
    ORACLE = "480454a0-fb10-432b-a963-8b0c0ffc6680"
    PROFILE = "commander_review"

    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        fallback = ROOT / "tests/fixtures/sepulchral-primordial-cards.json"
        fixture = Path(os.environ.get("QUORUNE_SEPULCHRAL_FIXTURE", str(fallback)))
        db = Path(cls.temporary.name) / "sepulchral-primordial.sqlite3"
        build_fixture_database([fixture], db)
        cls.db = CardDatabase(db)
        cls.registry = load_default_capability_registry()
        commander = "Isamaru, Hound of Konda"
        cls.deck = DeckDefinition("Graveyard target witnesses", [
            DeckEntry(commander, 1, "commander"), DeckEntry("Plains", 30),
        ], [commander])

    def world(self, seed, *, owner="A", zone="hand"):
        game = self.session(seed)
        source = self.add(game.engine, self.NAME, seat=owner, zone=zone)
        self.assertEqual(self.ORACLE, source.oracle_id)
        self.assert_closed(game, source)
        secret = self.add(game.engine, "Raging Goblin", seat="D", zone="hand", ref="primordial-d-private")
        return game, source, secret

    def start(self, game, *, mana=None):
        game.state.config.semantic_policy = "trusted_only"
        self.prepare(game, mana=mana)
        self.checkpoint(game)

    def current(self, game, card):
        return game.state.cards[card.object_id]

    def send(self, game, actor, command):
        result = game.act("pilot:" + actor, command)
        self.assertTrue(result.ok, result.summary)

    def reject(self, game, actor, command):
        def views():
            projector = StateProjector(self.db, game.state)
            return {seat: projector._snapshot("pilot:" + seat) for seat in "ABCD"}

        original = authoritative_state_hash(game.state)
        visible = views()
        result = game.act("pilot:" + actor, command)
        self.assertFalse(result.ok, result.summary)
        self.assertEqual(original, authoritative_state_hash(game.state))
        self.assertEqual(visible, views())

    def private_replay(self, game, secret, *, choice_actor=None):
        for seat in (*"ABCD", "spectator"):
            principal = "pilot:" + seat if seat != "spectator" else seat
            packet = game.packet(principal, full=True)
            encoded = json.dumps(packet)
            if seat == "D":
                self.assertIn(json.dumps(secret.ref), encoded)
            else:
                self.assertNotIn(json.dumps(secret.ref), encoded)
                self.assertNotIn(json.dumps(secret.object_id), encoded)
            if choice_actor is not None and seat != choice_actor:
                self.assertIsNone(packet["decision"])
        return self.replay(game, load=True)

    def offer(self, game, kind):
        decision = game.state.pending_decision
        self.assertEqual((kind, ["A"]), (decision.kind, decision.actors))
        choose, = [row for row in game.packet("pilot:A", full=True)["decision"]["legal_actions"] if row["id"] == "choose"]
        return choose

    def announcement(self, game):
        decide = self.resolve(game)
        self.assertEqual("semantic.target", decide.kind)
        offer = self.offer(game, "semantic.target")
        return {group["id"]: group for group in offer["target_schema"]["groups"]}

    def announce(self, game, *cards):
        self.offer(game, "semantic.target")
        return {"action_id": "choose", "targets": [{"group": "seat_" + card.owner.lower(), "ref": card.ref}
                                                   for card in cards]}

    def graveyard_choice(self, game):
        pending = self.resolve(game)
        self.assertEqual("semantic.choice", pending.kind)
        return self.offer(game, "semantic.choice")["choice_schema"]

    def finish_entry_triggers(self, game):
        decision = game.state.pending_decision
        self.assertEqual(("trigger.order", ["A"]), (decision.kind, decision.actors))
        rows = decision.payload_by_actor["A"]["triggers"]
        self.send(game, "A", {"action_id": "order", "triggers": [row["id"] for row in rows]})
        self.settle(game)
        return rows

    def test_closed_shape_rejects_changes_to_ownership_choice_and_capability(self):
        pinned = self.db.by_oracle_id(self.ORACLE)
        result = compile_oracle_card(pinned, capability_registry=self.registry, capability_profile=self.PROFILE)
        self.assertEqual("exact", result.status, result.material_residuals)
        trigger, = [node for node in result.faces[0].nodes if node.kind == "triggered_ability"]
        self.assertEqual(FrozenMap(opponent_graveyard_target_schema()), FrozenMap(trigger.target_schema))
        self.assertIn(CAPABILITY, trigger.capability_dependencies)
        for old, new in (("each opponent", "each player"), ("you may put", "put"), ("under your control", "under its owner's control")):
            with self.subTest(old=old):
                mutated = replace(pinned, oracle_text=pinned.oracle_text.replace(old, new))
                result = compile_oracle_card(mutated, capability_registry=self.registry, capability_profile=self.PROFILE)
                self.assertNotEqual("exact", result.status)

        game, source, _ = self.world(60824001)
        program, = [row for row in game.engine.semantics.programs_for_oracle(source.oracle_id)
                    if row.event == "permanent.enter.self"]
        deps = [value for value in program.capability_dependencies if value != CAPABILITY]
        changed = replace(program, capability_dependencies=tuple(deps),
                          capability_closure=self.registry.closure(deps, profile=self.PROFILE).to_dict())
        result = bind_semantic_program_runtime(changed, capability_registry=self.registry, profile=self.PROFILE)
        self.assertFalse(result["strict"])
        self.assertIn("capability:undeclared_runtime_dependency:" + CAPABILITY, result["blockers"])

    def test_reanimated_source_uses_its_controller_and_all_selected_creatures_enter_together(self):
        game, source, secret = self.world(60824002, owner="B", zone="graveyard")
        reanimate = self.add(game.engine, "Reanimate", zone="hand")
        expected = [
            self.add(game.engine, "Soul Warden", seat="B", zone="graveyard", ref="primordial-b-warden"),
            self.add(game.engine, "Soul Warden", seat="C", zone="graveyard", ref="primordial-c-warden"),
            self.add(game.engine, "Grizzly Bears", seat="D", zone="graveyard", ref="primordial-d-bears"),
        ]
        backup = self.add(game.engine, "Grizzly Bears", seat="B", zone="graveyard", ref="primordial-b-backup")
        own = self.add(game.engine, "Grizzly Bears", zone="graveyard", ref="primordial-own-grave")
        noncreature = self.add(game.engine, "Shock", seat="C", zone="graveyard")
        bounce = self.add(game.engine, "Unsummon", seat="B", zone="hand")
        game.state.players["B"].mana_pool["U"] = 1
        self.start(game, mana={"B": 1})
        self.cast_for(game, "A", reanimate, [source.ref])
        groups = self.announcement(game)
        self.assertEqual({"seat_b", "seat_c", "seat_d"}, set(groups))
        for index, seat in enumerate("bcd"):
            group = groups["seat_" + seat]
            self.assertEqual((0, 1), (group["min"], group["max"]))
            legal = {expected[index].ref}
            if seat == "b":
                legal.add(backup.ref)
            self.assertEqual(legal, set(group["legal_refs"]))
        self.assertEqual(("B", "A", 33), (self.current(game, source).owner, self.current(game, source).controller,
                                        game.state.players["A"].life))
        for actor, command in (
            ("B", self.announce(game, *expected)),
            ("A", self.announce(game, expected[0], backup)),
            ("A", self.announce(game, expected[0], expected[0])),
            ("A", self.announce(game, own)),
            ("A", self.announce(game, noncreature)),
            ("A", {"action_id": "choose", "targets": [{"group": "seat_b", "ref": expected[1].ref}]}),
        ):
            self.reject(game, actor, command)
        game = self.private_replay(game, secret, choice_actor="A")
        self.send(game, "A", self.announce(game, *expected))
        self.cast_for(game, "B", bounce, [source.ref])
        self.resolve_top(game)
        self.assertEqual(("hand", "B"), (self.current(game, source).zone, self.current(game, source).owner))
        selection = self.graveyard_choice(game)
        self.assertEqual({card.ref for card in expected}, set(selection["legal_refs"]))
        self.assertEqual((0, 3), (selection["minimum"], selection["maximum"]))
        refs = [row.ref for row in expected]
        for actor, cards in (("C", refs), ("A", [refs[0], refs[0]]), ("A", [backup.ref]), ("A", [own.ref])):
            self.reject(game, actor, {"action_id": "choose", "cards": cards})
        game = self.private_replay(game, secret, choice_actor="A")
        self.send(game, "A", {"action_id": "choose", "cards": list(reversed(refs))})
        rows = self.finish_entry_triggers(game)
        self.assertEqual(4, len(rows))
        self.assertEqual(37, game.state.players["A"].life)
        for owner, card in zip("BCD", expected, strict=True):
            landed = self.current(game, card)
            self.assertEqual(("battlefield", owner, "A"), (landed.zone, landed.owner, landed.controller))
        self.assertEqual("graveyard", self.current(game, backup).zone)
        self.private_replay(game, secret)

    def test_zero_targets_optional_subset_and_decline_all_resolve_without_new_targets(self):
        for branch in ("empty", "subset", "decline"):
            with self.subTest(branch=branch):
                game, source, secret = self.world(60824100 + len(branch))
                first = self.add(game.engine, "Grizzly Bears", seat="B", zone="graveyard", ref="primordial-b-empty")
                second = self.add(game.engine, "Grizzly Bears", seat="C", zone="graveyard", ref="primordial-c-empty")
                self.start(game, mana={"C": 5, "B": 2})
                self.cast_for(game, "A", source)
                self.announcement(game)
                announced = () if branch == "empty" else (first, second)
                self.send(game, "A", self.announce(game, *announced))
                if branch != "empty":
                    selection = self.graveyard_choice(game)
                    self.assertEqual({first.ref, second.ref}, set(selection["legal_refs"]))
                    chosen = [second.ref] if branch == "subset" else []
                    self.send(game, "A", {"action_id": "choose", "cards": chosen})
                self.settle(game)
                self.assertEqual("graveyard", self.current(game, first).zone)
                self.assertEqual(("battlefield", "A") if branch == "subset" else ("graveyard", "C"),
                                 (self.current(game, second).zone, self.current(game, second).controller))
                self.assertFalse(any(event.code == "target.illegal" for event in game.state.events))
                self.private_replay(game, secret)

    def test_lost_group_uses_survivors_and_all_lost_ends_the_ability(self):
        for all_lost in (False, True):
            with self.subTest(all_lost=all_lost):
                game, source, secret = self.world(60824200 + int(all_lost))
                removed = self.add(game.engine, "Grizzly Bears", seat="B", zone="graveyard", ref="primordial-b-stale")
                survivor = self.add(game.engine, "Grizzly Bears", seat="C", zone="graveyard", ref="primordial-c-survives")
                bystander = self.add(game.engine, "Grizzly Bears", seat="D", zone="graveyard", ref="primordial-d-unselected")
                crypt = self.add(game.engine, "Tormod's Crypt", seat="D")
                self.start(game, mana={"C": 5, "B": 2})
                self.cast_for(game, "A", source)
                self.announcement(game)
                cards = (removed,) if all_lost else (removed, survivor)
                self.send(game, "A", self.announce(game, *cards))
                self.priority(game, "D")
                ability, = game.engine._activated_abilities(crypt)
                self.send(game, "D", {"action_id": f"activate:{crypt.ref}:{ability.ability_id}", "targets": ["B"], "pay": "auto"})
                self.resolve_top(game)
                self.assertEqual("exile", self.current(game, removed).zone)
                game = self.private_replay(game, secret)
                if not all_lost:
                    selection = self.graveyard_choice(game)
                    self.assertEqual([survivor.ref], selection["legal_refs"])
                    self.reject(game, "A", {"action_id": "choose", "cards": [removed.ref]})
                    self.reject(game, "A", {"action_id": "choose", "cards": [bystander.ref]})
                    self.send(game, "A", {"action_id": "choose", "cards": [survivor.ref]})
                self.settle(game)
                self.assertEqual("graveyard" if all_lost else "battlefield", self.current(game, survivor).zone)
                self.assertEqual("graveyard", self.current(game, bystander).zone)
                self.assertEqual(1, sum(event.code == "target.illegal" for event in game.state.events))
                stopped = [event for event in game.state.events if event.code == "stack.counter"
                           and event.details.get("reason") == "all targets illegal on resolution"]
                self.assertEqual(int(all_lost), len(stopped))
                self.private_replay(game, secret)

    def test_actual_intimidate_keeps_shared_color_and_artifact_legal_blocks(self):
        game, source, secret = self.world(60824300, zone="battlefield")
        self.add(game.engine, "Grizzly Bears", seat="B", ref="primordial-nonblocking-green")
        black = self.add(game.engine, "Walking Corpse", seat="B")
        artifact = self.add(game.engine, "Memnite", seat="B")
        self.start(game)
        self.attack(game, ((source, "B"),))
        self.until(game, lambda row: row.state.pending_decision.kind == "combat.blockers")
        decision = game.packet("pilot:B", full=True)["decision"]
        self.assertEqual({black.ref, artifact.ref}, set(decision["ctx"]["legal_blocks"]))
        self.send(game, "B", {"action_id": "block", "blocks": {artifact.ref: source.ref}})
        self.until(game, lambda row: row.state.phase == "postcombat_main")
        self.assertEqual(("battlefield", "graveyard"), (self.current(game, source).zone, self.current(game, artifact).zone))
        self.assertEqual(40, game.state.players["B"].life)
        self.private_replay(game, secret)
