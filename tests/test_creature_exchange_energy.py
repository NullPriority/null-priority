"""Native control exchange, optional energy, and ability-kind Hexproof."""
from quorune.rules.capabilities import read_capability_registry_document

from dataclasses import replace
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry
from quorune.rules.creature_exchange_payment import CAPABILITY
from quorune.rules.evidence import validate_capability_evidence_index
from quorune.rules.evidence_storage import read_evidence_document
from quorune.semantic_choices import creature_exchange_payment
from scripts.build_test_database import build_fixture_database
from scripts.update_capability_evidence import build_index, discover_tests


class CreatureExchangeEnergyTests(InheritedNativeFixture, unittest.TestCase):
    card_name = "Volatile Stormdrake"

    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "creature-exchange-energy.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures/creature-exchange-energy-cards.json"], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        commander = "Isamaru, Hound of Konda"
        cls.deck = DeckDefinition("Creature control exchange", [
            DeckEntry(commander, 1, "commander"), DeckEntry("Plains", 30),
        ], [commander])

    def scene(self, seed, *, zone="hand"):
        game = self.session(seed)
        game.state.config.semantic_policy = "trusted_only"
        source = self.add(game.engine, self.card_name, zone=zone, ref="exchange-drake")
        self.assert_closed(game, source)
        return game, source

    def start(self, game, *cards, pools=None, active="A", energy=0):
        for card in cards:
            self.assert_closed(game, card)
        mana_by_seat = dict(pools or {})
        self.prepare(game, actor=active, active=active, mana=mana_by_seat.pop(active, {}))
        if active != "A":
            game.state.current_turn = replace(game.state.current_turn, player=active)
            game.state.last_normal_turn_player = active
        for seat, mana in mana_by_seat.items():
            game.state.players[seat].mana_pool.update(mana)
        game.state.players["A"].energy = energy
        self.checkpoint(game)

    def receive(self, game, seat, command):
        result = game.act("pilot:" + seat, command)
        self.assertTrue(result.ok, result.summary)

    def reject(self, game, seat, command):
        before = authoritative_state_hash(game.state), len(game.commands)
        result = game.act("pilot:" + seat, command)
        self.assertFalse(result.ok, result.summary)
        self.assertEqual(before, (authoritative_state_hash(game.state), len(game.commands)))

    def trigger(self, game, drake, target, *, excluded=()):
        self.cast_for(game, "A", drake)
        self.resolve_top(game)
        decision = game.state.pending_decision
        self.assertEqual(("semantic.target", ["A"]), (decision.kind, decision.actors))
        group, = game.packet("pilot:A", full=True)["decision"]["ctx"]["target_schema"]["groups"]
        self.assertIn(target.ref, group["legal_refs"])
        for card in excluded:
            self.assertNotIn(card.ref, group["legal_refs"])
            self.reject(game, "A", {"action_id": "choose", "targets": [card.ref]})
        self.target(game, "A", [target.ref])
        return game.state.stack[-1]

    def payer(self, game, target, amount):
        decision = self.resolve(game)
        self.assertIsNotNone(decision)
        self.assertEqual(("semantic.choice", ["A"]), (decision.kind, decision.actors))
        packet = game.packet("pilot:A", full=True)["decision"]
        self.assertEqual((target.ref, amount), (packet["ctx"]["target"], packet["ctx"]["energy_price"]),
                         "payment must quote the exchanged permanent's current mana value")
        return packet

    def test_native_exchange_quotes_the_copied_creature_mana_value_and_retains_control(self):
        game, drake = self.scene(70112001)
        clone = self.add(game.engine, "Clone", zone="hand", seat="B")
        model = self.add(game.engine, "Grizzly Bears", seat="C", ref="public-copy-model")
        friendly = self.add(game.engine, "Grizzly Bears", ref="already-controls-creature")
        hidden = self.add(game.engine, "Shivan Dragon", zone="hand", seat="D", ref="D-private-exchange-model")
        bounce = self.add(game.engine, "Unsummon", zone="hand", seat="C")
        flash = self.add(game.engine, "Vedalken Orrery", seat="B")
        self.start(game, clone, model, bounce, flash,
                   pools={"A": {"C": 1, "U": 1}, "B": {"C": 3, "U": 1}, "C": {"U": 1}}, energy=1)
        self.cast_for(game, "B", clone)
        pending = self.resolve(game)
        self.assertEqual(("replacement.order", ["B"]), (pending.kind, pending.actors))
        options = game.packet("pilot:B", full=True)["decision"]["ctx"]["options"]
        selected, = (option["id"] for option in options if not option.get("decline") and option["id"].endswith(":" + model.ref))
        self.receive(game, "B", {"action_id": "choose", "replacement": selected})
        self.assertIsNone(self.resolve(game))
        self.assertEqual(2, game.engine._effective_card_data(game.state.cards[clone.object_id])["mana_value"])
        self.trigger(game, drake, clone, excluded=(friendly, hidden))
        self.payer(game, clone, 2)
        for principal in ("pilot:B", "pilot:C", "pilot:D", "spectator"):
            public = game.packet(principal, full=True)
            self.assertIsNone(public["decision"])
            if principal != "pilot:D":
                self.assertNotIn(hidden.ref, json.dumps(public))
        self.assertNotIn(hidden.ref, json.dumps(game.packet("pilot:A", full=True)))
        self.assertEqual(5, game.state.players["A"].energy)
        self.assertEqual(("B", "A"), (game.state.cards[drake.object_id].controller, game.state.cards[clone.object_id].controller))
        pay = {"action_id": "choose", "choice": "pay"}
        self.reject(game, "D", pay)
        game = self.replay(game, load=True)
        self.receive(game, "A", pay)
        self.assertEqual(3, game.state.players["A"].energy)
        self.cast_for(game, "C", bounce, [drake.ref])
        self.assertIsNone(self.resolve(game))
        self.assertEqual("hand", game.state.cards[drake.object_id].zone)
        self.assertEqual(("battlefield", "A"), (game.state.cards[clone.object_id].zone, game.state.cards[clone.object_id].controller))
        game = self.replay(game, load=True)
        self.priority(game, "A")
        self.receive(game, "A", {"action_id": "concede", "choices": {"confirm_concede": True}})
        self.assertFalse(game.state.players["A"].in_game)
        self.assertEqual(("battlefield", "B"), (game.state.cards[clone.object_id].zone, game.state.cards[clone.object_id].controller))
        self.replay(game, load=True)

    def test_decline_and_unaffordable_costs_sacrifice_only_the_exchanged_creature(self):
        for mode in ("decline", "unaffordable", "prevent_gain"):
            with self.subTest(mode=mode):
                game, drake = self.scene(70112100 + len(mode))
                name = "Shivan Dragon" if mode == "unaffordable" else "Grizzly Bears"
                target = self.add(game.engine, name, seat="B", ref="exchanged-to-sacrifice")
                support = (self.add(game.engine, "Solemnity", seat="D"),) if mode == "prevent_gain" else ()
                observer = self.add(game.engine, "Mortician Beetle", seat="C", ref="public-sacrifice-observer")
                self.start(game, observer, *support, pools={"A": {"C": 1, "U": 1}})
                self.trigger(game, drake, target)
                if mode == "decline":
                    self.payer(game, target, 2)
                    self.receive(game, "A", {"action_id": "choose", "choice": "decline"})
                decision = self.resolve(game)
                if decision is not None:
                    self.assertEqual(("semantic.choice", ["C"]), (decision.kind, decision.actors))
                    self.receive(game, "C", {"action_id": "choose", "choice": "decline"})
                self.assertEqual(0 if support else 4, game.state.players["A"].energy)
                self.assertEqual("B", game.state.cards[drake.object_id].controller)
                self.assertIn(target.object_id, game.state.players["B"].zones["graveyard"])
                self.assertTrue(any(event.code == "stack.trigger" and event.details.get("source") == observer.ref
                                    for event in game.state.events), "the real sacrifice triggers Mortician Beetle")
                self.replay(game)

    def test_zero_cost_remains_optional_and_does_not_remove_energy(self):
        game, drake = self.scene(70112201)
        soldiers = self.add(game.engine, "Raise the Alarm", seat="B", zone="hand")
        self.start(game, soldiers, pools={"A": {"C": 1, "U": 1}, "B": {"C": 1, "W": 1}})
        self.cast_for(game, "B", soldiers)
        self.assertIsNone(self.resolve(game))
        body, companion = (card for card in game.state.cards.values()
                           if card.is_token and card.controller == "B" and card.zone == "battlefield")
        self.trigger(game, drake, body)
        self.payer(game, body, 0)
        self.receive(game, "A", {"action_id": "choose", "choice": "pay"})
        self.assertEqual(4, game.state.players["A"].energy)
        self.assertEqual(("A", "B"), tuple(game.state.cards[card.object_id].controller for card in (body, companion)))
        self.replay(game, load=True)

    def test_exchange_requires_both_original_subjects_and_different_current_controllers(self):
        for mode in ("source_leaves", "target_leaves", "same_controller", "third_controller"):
            with self.subTest(mode=mode):
                game, drake = self.scene(70112300 + len(mode))
                target = self.add(game.engine, "Grizzly Bears", seat="B", ref="exchange-opponent-creature")
                third = mode == "third_controller"
                answer_seat = "C" if third else "B"
                move_control = mode in ("same_controller", "third_controller")
                spell = self.add(game.engine, "Word of Seizing" if move_control else "Unsummon",
                                 seat=answer_seat, zone="hand")
                reply = {"C": 3, "R": 2} if move_control else {"U": 1}
                self.start(game, spell, pools={"A": {"C": 1, "U": 1}, answer_seat: reply})
                self.trigger(game, drake, target)
                victim = target if mode == "target_leaves" else drake
                self.cast_for(game, answer_seat, spell, [victim.ref])
                self.resolve_top(game)
                if third:
                    self.payer(game, target, 2)
                    self.assertEqual(("B", "C"), (game.state.cards[drake.object_id].controller,
                                                   game.state.cards[target.object_id].controller))
                    self.receive(game, "A", {"action_id": "choose", "choice": "decline"})
                    self.assertEqual(4, game.state.players["A"].energy)
                    self.assertEqual(("battlefield", "C"), (game.state.cards[target.object_id].zone,
                                                             game.state.cards[target.object_id].controller))
                else:
                    self.assertIsNone(self.resolve(game))
                    self.assertEqual(0, game.state.players["A"].energy)
                    if mode == "same_controller":
                        self.assertEqual(("B", "B"), (game.state.cards[drake.object_id].controller,
                                                       game.state.cards[target.object_id].controller))
                self.replay(game, load=True)

    def activation_offer(self, game, seat, card):
        self.priority(game, seat)
        actions = game.packet("pilot:" + seat, full=True)["decision"]["ctx"]["legal"]["actions"]
        offer, = (row for row in actions if row["id"].startswith(f"activate:{card.ref}:") and row.get("target_schema"))
        return offer

    def test_hexproof_blocks_both_opponent_ability_kinds_and_allows_native_spell_targets(self):
        game, drake = self.scene(70112401, zone="battlefield")
        opposing = self.add(game.engine, "Prodigal Sorcerer", seat="B", ref="opposing-activated-source")
        own = self.add(game.engine, "Prodigal Sorcerer", ref="own-activated-source")
        other_creature = self.add(game.engine, "Grizzly Bears", seat="C", ref="other-legal-trigger-target")
        kill = self.add(game.engine, "Ravenous Chupacabra", seat="B", zone="hand")
        bounce = self.add(game.engine, "Unsummon", seat="D", zone="hand")
        for card in (own, opposing):
            card.acquired_control_turn_count = -1
        self.start(game, own, opposing, kill, bounce, active="B", pools={"B": {"C": 2, "B": 2}, "D": {"U": 1}})
        before = self.activation_offer(game, "B", opposing)
        self.assertNotIn(drake.ref, before["target_schema"]["legal_refs"])
        self.reject(game, "B", {"action_id": before["id"], "targets": [drake.ref], "pay": "auto"})
        self.cast_for(game, "B", kill)
        self.resolve_top(game)
        occurrence = game.state.pending_decision
        self.assertEqual(("semantic.target", ["B"]), (occurrence.kind, occurrence.actors))
        group, = game.packet("pilot:B", full=True)["decision"]["ctx"]["target_schema"]["groups"]
        self.assertNotIn(drake.ref, group["legal_refs"])
        self.assertIn(other_creature.ref, group["legal_refs"])
        self.reject(game, "B", {"action_id": "choose", "targets": [drake.ref]})
        self.target(game, "B", [other_creature.ref])
        self.assertIsNone(self.resolve(game))
        self.assertEqual("graveyard", game.state.cards[other_creature.object_id].zone)
        self.assertIn("flying", game.engine._combat_keywords(game.state.cards[drake.object_id]))
        before = self.activation_offer(game, "A", own)
        self.assertIn(drake.ref, before["target_schema"]["legal_refs"])
        self.receive(game, "A", {"action_id": before["id"], "targets": [drake.ref], "pay": "auto"})
        self.assertIsNone(self.resolve(game))
        self.assertEqual(1, game.state.cards[drake.object_id].marked_damage)
        self.cast_for(game, "D", bounce, [drake.ref])
        self.assertIsNone(self.resolve(game))
        self.assertEqual("hand", game.state.cards[drake.object_id].zone)
        self.replay(game, load=True)

    def test_effective_mana_value_native_control_kills_a_wrong_price_mutant(self):
        actual = creature_exchange_payment._quote_subject

        def printed_price(effect, query):
            return replace(actual(effect, query), mana_value=4)

        with patch.object(creature_exchange_payment, "_quote_subject", side_effect=printed_price):
            with self.assertRaisesRegex(AssertionError, "payment must quote the exchanged permanent"):
                self.test_native_exchange_quotes_the_copied_creature_mana_value_and_retains_control()

    def test_withdrawing_exchange_authority_preserves_printed_hexproof_and_flying(self):
        card = self.db.lookup(self.card_name, fuzzy=False)
        profile = "commander_review"
        ir = compile_oracle_card(card, capability_registry=self.registry, capability_profile=profile)
        self.assertEqual([True, True], [node.exact for node in ir.faces[0].nodes])
        raw = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
        authority = next(row for row in raw["capabilities"] if row["id"] == CAPABILITY)
        authority.update(status="blocked", blockers=["withheld creature-exchange energy authority"])
        registry = CapabilityRegistry(raw)
        declarations = read_evidence_document(ROOT / "platform/capability-evidence-declarations.json")
        index = build_index(registry_value=raw, declaration_source=declarations,
                            discovered_test_ids=set(discover_tests(ROOT).values()))
        registry.mark_evidence_verified(validate_capability_evidence_index(index, registry=registry))
        partial = compile_oracle_card(card, capability_registry=registry, capability_profile=profile)
        self.assertEqual([True, False], [node.exact for node in partial.faces[0].nodes])
