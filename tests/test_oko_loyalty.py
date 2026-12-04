"""Native indefinite Elk layers and low-power loyalty control exchanges."""

from dataclasses import replace
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from optional_result_followup_fixture import OptionalResultFollowupFixture
from quorune.attachments import attach_objects
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.projection import StateProjector
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.loyalty_creature_overwrite import CAPABILITY
from scripts.build_test_database import build_fixture_database


class OkoLoyaltyNativeTests(InheritedNativeFixture, unittest.TestCase):
    NAME = "Oko, Thief of Crowns"
    PROFILE = "commander_review"

    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        tracked = ROOT / "tests/fixtures/oko-thief-of-crowns-cards.json"
        fixture = Path(os.environ.get("QUORUNE_OKO_FIXTURE", str(tracked)))
        database = Path(cls.temporary.name) / "oko-loyalty.sqlite3"
        build_fixture_database([fixture], database)
        cls.db = CardDatabase(database)
        cls.registry = load_default_capability_registry()
        commander = "Isamaru, Hound of Konda"
        cls.deck = DeckDefinition("Loyalty results", [DeckEntry(commander, 1, "commander"),
                                    DeckEntry("Plains", 30)], [commander])

    def world(self, seed, *, loyalty=None):
        game = self.session(seed)
        source = self.add(game.engine, self.NAME, zone="hand" if loyalty is None else "battlefield")
        self.assertEqual("60c60923-ff1b-43f7-8768-731499fcffc9", source.oracle_id)
        self.assert_closed(game, source)
        if loyalty is not None:
            source.counters["loyalty"] = loyalty
        secret = self.add(game.engine, "Raging Goblin", seat="D", zone="hand", ref="oko-d-owner-private")
        return game, source, secret

    def start(self, game, mana=None):
        self.prepare(game, mana={"C": 1, "G": 1, "U": 1} if mana is None else mana)
        self.checkpoint(game)

    def current(self, game, card):
        return game.state.cards[card.object_id]

    def stats(self, game, card):
        return tuple(game.engine._numeric_stat(card.object_id, stat) for stat in ("power", "toughness"))

    def types(self, game, card):
        return tuple(set(part) for part in game.engine._effective_type_parts(self.current(game, card)))

    def choices(self, game, seat):
        self.priority(game, seat)
        return game.packet(f"pilot:{seat}", full=True)["decision"]["ctx"]["legal"]["actions"]

    def accept(self, game, seat, command):
        result = game.act(f"pilot:{seat}", command)
        self.assertTrue(result.ok, result.summary)

    def reject(self, game, seat, command):
        before = authoritative_state_hash(game.state)
        def views():
            return {actor: StateProjector(self.db, game.state)._snapshot(f"pilot:{actor}") for actor in "ABCD"}
        original = views()
        result = game.act(f"pilot:{seat}", command)
        self.assertFalse(result.ok, result.summary)
        self.assertEqual(before, authoritative_state_hash(game.state))
        self.assertEqual(original, views())

    def private(self, game, secret):
        for seat in "ABCD":
            packet = json.dumps(game.packet(f"pilot:{seat}", full=True))
            self.assertEqual(seat == "D", json.dumps(secret.ref) in packet)
            if seat != "D":
                self.assertNotIn(json.dumps(secret.object_id), packet)

    def loyalty(self, game, source, amount, targets=(), *, accepted=True):
        self.priority(game, "A")
        current = self.current(game, source)
        ability, = [item for item in game.engine._activated_abilities(current) if item.loyalty_delta == amount]
        command = {"action_id": f"activate:{current.ref}:{ability.ability_id}", "targets": list(targets), "pay": "auto"}
        action = self.accept if accepted else self.reject
        action(game, "A", command)

    def cast_oko(self, game, source):
        self.cast_for(game, "A", source)
        self.resolve_top(game)
        self.assertEqual(4, self.current(game, source).counters["loyalty"])

    def test_exact_three_printed_loyalty_abilities_and_unsupported_variants(self):
        card = self.db.lookup(self.NAME, fuzzy=False)
        ir = compile_oracle_card(card, capability_registry=self.registry, capability_profile=self.PROFILE)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        self.assertEqual(3, len(ir.faces[0].nodes))
        self.assertEqual([2, 1, -5], [node.cost["loyalty_delta"] for node in ir.faces[0].nodes])
        self.assertIn(CAPABILITY, ir.faces[0].nodes[1].capability_dependencies)
        for old, new in (("green Elk", "blue Elk"), ("3/3.", "4/4."),
                         ("power 3 or less", "power 4 or less")):
            with self.subTest(text=new):
                altered = replace(card, oracle_text=card.oracle_text.replace(old, new))
                self.assertNotEqual(card.oracle_text, altered.oracle_text)
                changed = compile_oracle_card(altered, capability_registry=self.registry,
                                               capability_profile=self.PROFILE)
                self.assertNotEqual("exact", changed.status)

    def test_actual_food_cost_and_once_per_turn_loyalty(self):
        game, source, secret = self.world(6060001)
        self.add(game.engine, "Gingerbrute", seat="B")
        self.start(game, {"C": 3, "G": 1, "U": 1})
        self.cast_oko(game, source)
        self.loyalty(game, source, 2)
        self.assertEqual(6, self.current(game, source).counters["loyalty"])
        self.assertIsNone(self.resolve(game))
        food, = [card for card in game.state.cards.values() if card.is_token and card.zone == "battlefield"]
        self.assertEqual(({"artifact"}, {"food"}, set()), self.types(game, food))
        other, = [card for card in game.state.cards.values() if card.printed_name == "Gingerbrute"]
        self.loyalty(game, source, 1, [other.ref], accepted=False)
        ability, = game.engine._activated_abilities(food)
        command = {"action_id": f"activate:{food.ref}:{ability.ability_id}", "pay": "auto"}
        self.reject(game, "B", command)
        self.accept(game, "A", command)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(43, game.state.players["A"].life)
        self.assertEqual(0, game.state.players["A"].mana_pool["C"])
        self.reject(game, "A", command)
        self.private(game, secret)
        self.replay(game, load=True)

    def test_elk_uses_timestamp_order_preserves_legendary_counters_and_later_ability(self):
        game, source, secret = self.world(6060002)
        target, = [card for card in game.state.cards.values() if card.is_commander and card.owner == "B"]
        game.engine.move_card(target.object_id, "battlefield", controller="B", log=False)
        self.current(game, target).counters["+1/+1"] = 1
        earlier = self.add(game.engine, "Turn to Frog", seat="B", zone="hand", ref="oko-earlier-frog")
        growth = self.add(game.engine, "Giant Growth", seat="C", zone="hand")
        flying = self.add(game.engine, "Jump", seat="D", zone="hand")
        later = self.add(game.engine, "Turn to Frog", seat="D", zone="hand", ref="oko-later-frog")
        for control in (earlier, growth, flying, later):
            self.assert_closed(game, control)
        game.state.players["B"].mana_pool.update({"C": 1, "U": 1})
        game.state.players["C"].mana_pool["G"] = 1
        game.state.players["D"].mana_pool.update({"C": 1, "U": 2})
        self.start(game)
        self.cast_oko(game, source)
        self.loyalty(game, source, 1, [target.ref])
        self.cast_for(game, "B", earlier, [target.ref])
        self.resolve_top(game)
        self.assertEqual((2, 2), self.stats(game, target))
        self.cast_for(game, "C", growth, [target.ref])
        self.resolve_top(game)
        self.assertEqual((5, 5), self.stats(game, target))
        self.assertIsNone(self.resolve(game))
        self.assertEqual(({"creature"}, {"elk"}, {"legendary"}), self.types(game, target))
        self.assertEqual((7, 7), self.stats(game, target))
        self.assertEqual(["G"], list(game.engine._effective_card_data(self.current(game, target))["colors"]))
        game = self.replay(game, load=True)
        self.cast_for(game, "D", flying, [target.ref])
        self.resolve_top(game)
        self.assertIn("flying", game.engine._combat_keywords(self.current(game, target)))
        self.cast_for(game, "D", later, [target.ref])
        self.resolve_top(game)
        self.assertEqual((5, 5), self.stats(game, target))
        self.assertNotIn("flying", game.engine._combat_keywords(self.current(game, target)))
        OptionalResultFollowupFixture.finish_turn(self, game)
        self.assertEqual(({"creature"}, {"elk"}, {"legendary"}), self.types(game, target))
        self.assertEqual((4, 4), self.stats(game, target))
        self.private(game, secret)
        self.replay(game, load=True)

    def test_temporary_artifact_creature_stays_elk_after_cleanup_and_originator_concession(self):
        game, source, secret = self.world(6060003)
        land = self.add(game.engine, "Mishra's Factory", seat="B")
        other = self.add(game.engine, "Grizzly Bears", seat="C")
        self.assert_closed(game, land)
        game.state.players["B"].mana_pool["C"] = 1
        self.start(game)
        self.cast_oko(game, source)
        self.loyalty(game, source, 1, [land.ref], accepted=False)
        self.priority(game, "B")
        animation, = [ability for ability in game.engine._activated_abilities(land) if ability.cost_text == "{1}"]
        self.accept(game, "B", {"action_id": f"activate:{land.ref}:{animation.ability_id}", "pay": "auto"})
        self.resolve_top(game)
        self.assertEqual({"artifact", "creature", "land"}, self.types(game, land)[0])
        self.loyalty(game, source, 1, [land.ref])
        self.assertIsNone(self.resolve(game))
        self.assertEqual(({"creature"}, {"elk"}, set()), self.types(game, land))
        self.assertFalse(game.engine._activated_abilities(self.current(game, land)))
        self.assertEqual((3, 3), self.stats(game, land))
        self.assertEqual((2, 2), self.stats(game, other))
        OptionalResultFollowupFixture.finish_turn(self, game)
        game = self.replay(game, load=True)
        self.assertEqual(({"creature"}, {"elk"}, set()), self.types(game, land))
        self.priority(game, "A")
        self.accept(game, "A", {"action_id": "concede", "choices": {"confirm_concede": True}})
        self.assertNotIn("A", game.engine.active_seats)
        self.assertEqual("battlefield", self.current(game, land).zone)
        self.assertEqual(({"creature"}, {"elk"}, set()), self.types(game, land))
        self.assertEqual((3, 3), self.stats(game, land))
        self.private(game, secret)
        self.replay(game, load=True)

    def test_marked_damage_becomes_lethal_after_exact_base_setting(self):
        game, source, secret = self.world(6060004)
        wall = self.add(game.engine, "Wall of Stone", seat="B")
        bolt = self.add(game.engine, "Lightning Bolt", seat="C", zone="hand")
        self.assert_closed(game, bolt)
        game.state.players["C"].mana_pool["R"] = 1
        self.start(game)
        self.cast_oko(game, source)
        self.loyalty(game, source, 1, [wall.ref])
        self.cast_for(game, "C", bolt, [wall.ref])
        self.resolve_top(game)
        self.assertEqual("battlefield", self.current(game, wall).zone)
        self.assertEqual(3, self.current(game, wall).marked_damage)
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        self.assertEqual("graveyard", self.current(game, wall).zone)
        self.private(game, secret)
        self.replay(game, load=True)

    def test_exchange_keeps_attachments_and_control_survives_source_loss_and_power_growth(self):
        game, source, secret = self.world(6060005, loyalty=5)
        gear = self.add(game.engine, "Bonesplitter", seat="C", zone="hand")
        game.engine.move_card(gear.object_id, "battlefield", controller="A", log=False)
        gear = self.current(game, gear)
        self.assertEqual(("C", "A"), (gear.owner, gear.controller))
        wearer = self.add(game.engine, "Grizzly Bears", ref="oko-equipment-old-wearer")
        elf = self.add(game.engine, "Llanowar Elves", seat="B")
        aura = self.add(game.engine, "Pacifism", seat="C")
        next_wearer = self.add(game.engine, "Grizzly Bears", seat="B", ref="oko-equipment-new-wearer")
        self.add(game.engine, "Plains", seat="B")
        fortress = self.add(game.engine, "Darksteel Citadel")
        land = self.add(game.engine, "Plains", ref="oko-unqualified-land")
        growth = self.add(game.engine, "Giant Growth", seat="C", zone="hand")
        game.state.players["C"].mana_pool["G"] = 1
        for control in (gear, aura, growth):
            self.assert_closed(game, control)
        attach_objects(game.state.cards, aura, elf, source_timestamp=aura.zone_timestamp, players=game.state.players)
        self.start(game, {"C": 1})
        equip, = [card for card in game.engine._activated_abilities(gear) if card.cost_text == "{1}"]
        self.accept(game, "A", {"action_id": f"activate:{gear.ref}:{equip.ability_id}",
                                "pay": "auto", "targets": [wearer.ref]})
        self.assertIsNone(self.resolve(game))
        self.assertEqual(wearer.object_id, self.current(game, gear).attached_to)
        exchange, = [ability for ability in game.engine._activated_abilities(source) if ability.loyalty_delta == -5]
        action, = [action for action in self.choices(game, "A") if action["id"] == f"activate:{source.ref}:{exchange.ability_id}"]
        own, rival = action["target_schema"]["groups"]
        self.assertIn(fortress.ref, own["legal_refs"])
        self.assertNotIn(land.ref, own["legal_refs"])
        self.assertIn(elf.ref, rival["legal_refs"])
        self.loyalty(game, source, -5, [gear.ref, elf.ref])
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        self.assertEqual("graveyard", self.current(game, source).zone)
        self.assertEqual(("B", wearer.object_id), (self.current(game, gear).controller, self.current(game, gear).attached_to))
        self.assertEqual(("A", "C", elf.object_id),
            (self.current(game, elf).controller, self.current(game, aura).controller, self.current(game, aura).attached_to))
        self.cast_for(game, "C", growth, [elf.ref])
        self.resolve_top(game)
        self.assertEqual((4, 4), self.stats(game, elf))
        self.assertEqual("A", self.current(game, elf).controller)
        OptionalResultFollowupFixture.finish_turn(self, game)
        self.until(game, lambda state: state.state.active_player == "B" and state.state.phase == "precombat_main"
                   and state.pending_principals() == ["pilot:B"])
        self.accept(game, "B", {"action_id": f"activate:{gear.ref}:{equip.ability_id}",
                                "pay": "auto", "targets": [next_wearer.ref]})
        self.assertIsNone(self.resolve(game))
        self.assertEqual(next_wearer.object_id, self.current(game, gear).attached_to)
        self.assertEqual("A", self.current(game, elf).controller)
        self.priority(game, "A")
        self.accept(game, "A", {"action_id": "concede", "choices": {"confirm_concede": True}})
        self.assertEqual(("C", "B", next_wearer.object_id), (self.current(game, gear).owner,
            self.current(game, gear).controller, self.current(game, gear).attached_to))
        self.assertEqual(("B", "C", elf.object_id),
            (self.current(game, elf).controller, self.current(game, aura).controller, self.current(game, aura).attached_to))
        self.private(game, secret)
        self.replay(game, load=True)

    def test_exchange_is_atomic_when_power_controller_or_incarnation_changes(self):
        active = (("Giant Growth", {"G": 1}), ("Act of Aggression", {"C": 3, "R": 2}),
                  ("Cloudshift", {"W": 1}))
        for index, (name, mana) in enumerate(active):
            with self.subTest(response=name):
                game, source, secret = self.world(6060006 + index, loyalty=6)
                own = self.add(game.engine, "Grizzly Bears", ref="oko-give-creature")
                victim = self.add(game.engine, "Llanowar Elves", seat="B")
                high = self.add(game.engine, "Grizzly Bears", seat="C", ref="oko-too-large")
                high.counters["+1/+1"] = 2
                response = self.add(game.engine, name, seat="B", zone="hand")
                self.assert_closed(game, response)
                game.state.players["B"].mana_pool.update(mana)
                self.start(game, {})
                self.loyalty(game, source, -5, [own.ref, high.ref], accepted=False)
                self.loyalty(game, source, -5, [victim.ref, own.ref], accepted=False)
                self.loyalty(game, source, -5, [own.ref], accepted=False)
                self.loyalty(game, source, -5, [own.ref, victim.ref])
                old = self.current(game, victim).logical_object_id
                if name == "Act of Aggression":
                    self.priority(game, "B")
                    offered = self.action(game, "B", response)
                    option, = [row for row in offered["cost_options"] if not row.get("additional_life")]
                    self.accept(game, "B", {"action_id": offered["id"], "cost_option": option["id"],
                                           "targets": [own.ref], "pay": "auto"})
                else:
                    self.cast_for(game, "B", response, [victim.ref])
                self.resolve_top(game)
                if name == "Cloudshift":
                    self.assertNotEqual(old, self.current(game, victim).logical_object_id)
                if name == "Giant Growth":
                    self.assertEqual((4, 4), self.stats(game, victim))
                self.assertIsNone(self.resolve(game))
                self.assertEqual("B", self.current(game, victim).controller)
                self.assertEqual("B" if name == "Act of Aggression" else "A", self.current(game, own).controller)
                self.assertEqual(1, self.current(game, source).counters["loyalty"])
                self.private(game, secret)
                self.replay(game, load=True)
