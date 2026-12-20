"""Native modal creature counts and scoped player-target revalidation."""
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
from quorune.oracle_ir import _reviewed_effect_template, compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry
from quorune.rules.evidence import validate_capability_evidence_index
from quorune.rules.evidence_storage import read_evidence_document
from quorune.rules.target_player_query_amounts import TARGET_PLAYER_CREATURE_TOKENS_CAPABILITY
from quorune.semantic_runtime import target_player_query_amounts
from quorune.target_player_query_amount_model import TargetPlayerQueryAmountSpec, target_player_creature_count_amount
from quorune.targets import mode_effects
from scripts.build_test_database import build_fixture_database
from scripts.update_capability_evidence import build_index, discover_tests


class ModalCreatureCountTests(InheritedNativeFixture, unittest.TestCase):
    name = "Will of the Mardu"
    tokens = "mode_1"
    damage = "mode_2"

    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        database = Path(cls.temporary.name) / "modal-creature-count.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures/modal-creature-count-cards.json"], database)
        cls.db = CardDatabase(database)
        cls.registry = load_default_capability_registry()
        commander = "Isamaru, Hound of Konda"
        cls.deck = DeckDefinition("Modal creature counts", [
            DeckEntry(commander, 1, "commander"), DeckEntry("Plains", 30),
        ], [commander])

    def scene(self, seed, *, commander=None):
        game = self.session(seed)
        game.state.config.semantic_policy = "trusted_only"
        spell = self.add(game.engine, self.name, zone="hand", ref="native-mardu-will")
        self.assert_closed(game, spell)
        if commander is None:
            return game, spell, None
        designated, = (card for card in game.state.cards.values() if card.owner == commander and card.is_commander)
        game.engine.move_card(designated.object_id, "battlefield", controller="A", log=False)
        return game, spell, game.state.cards[designated.object_id]

    def start(self, game, *cards, mana=None, opponents=None):
        for card in cards:
            self.assert_closed(game, card)
        self.prepare(game, mana={"C": 2, "W": 1} if mana is None else mana)
        for seat, pool in (opponents or {}).items():
            game.state.players[seat].mana_pool.update(pool)
        self.checkpoint(game)

    def receive(self, game, seat, command):
        result = game.act("pilot:" + seat, command)
        self.assertTrue(result.ok, result.summary)

    def reject(self, game, seat, command):
        before = authoritative_state_hash(game.state), len(game.commands)
        denied = game.act("pilot:" + seat, command)
        self.assertFalse(denied.ok, denied.summary)
        self.assertEqual(before, (authoritative_state_hash(game.state), len(game.commands)))

    def cast_offer(self, game, source):
        self.priority(game, "A")
        actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        offer, = (row for row in actions if row["id"] == f"cast:{source.ref}")
        return offer

    def mode_command(self, offer, modes, targets, **payment):
        return {"action_id": offer["id"], "modes": list(modes), "targets": list(targets),
                "pay": "auto", **payment}

    def warriors(self, game):
        cards = [card for card in game.state.cards.values()
                 if card.is_token and card.zone == "battlefield" and card.controller == "A"]
        for card in cards:
            value = game.engine._effective_card_data(card)
            self.assertEqual((["R"], "1", "1"), (value["colors"], str(value["power"]), str(value["toughness"])))
            self.assertIn("warrior", game.engine._type_parts(value["type_line"])[1])
        return cards

    def test_independent_modes_use_the_correct_counts_and_accept_zero(self):
        for mode, target_player, expected in ((self.tokens, "B", 1), (self.tokens, "C", 0), (self.damage, "B", 0)):
            with self.subTest(mode=mode, target=target_player):
                game, spell, _ = self.scene(60820100 + len(mode) + ord(target_player))
                enemy = self.add(game.engine, "Shivan Dragon", seat="B", ref="actual-target-creature")
                self.start(game, enemy)
                offer = self.cast_offer(game, spell)
                schema = offer["target_schema"]
                self.assertEqual(1, schema["max_modes"])
                group, = schema["mode_schemas"][self.tokens]["groups"]
                self.assertEqual(set("ABCD"), set(group["legal_refs"]))
                group, = schema["mode_schemas"][self.damage]["groups"]
                self.assertEqual([enemy.ref], group["legal_refs"])
                wrong = [enemy.ref] if mode == self.tokens else [target_player]
                self.reject(game, "A", self.mode_command(offer, [mode], wrong))
                self.reject(game, "A", self.mode_command(offer, [self.tokens, self.damage], [target_player, enemy.ref]))
                chosen = [target_player] if mode == self.tokens else [enemy.ref]
                self.receive(game, "A", self.mode_command(offer, [mode], chosen))
                self.assertIsNone(self.resolve(game))
                self.assertEqual(expected, len(self.warriors(game)), "only the target's creatures start the token batch")
                self.assertEqual(0, game.state.cards[enemy.object_id].marked_damage)
                self.replay(game)

    def test_both_modes_use_sequential_live_counts_after_the_borrowed_commander_is_lost(self):
        game, spell, commander = self.scene(60820112, commander="B")
        friendly = self.add(game.engine, "Grizzly Bears")
        target = self.add(game.engine, "Shivan Dragon", seat="C", ref="damage-only-recipient")
        seize = self.add(game.engine, "Word of Seizing", seat="B", zone="hand")
        secret = self.add(game.engine, "Grizzly Bears", seat="D", zone="hand", ref="unrelated-D-private-creature")
        self.start(game, friendly, target, seize, opponents={"B": {"C": 3, "R": 2}})
        self.assertTrue(commander.is_commander)
        self.assertEqual(("B", "A"), (commander.owner, commander.controller))
        offer = self.cast_offer(game, spell)
        self.assertEqual(2, offer["target_schema"]["max_modes"])
        command = self.mode_command(offer, [self.tokens, self.damage], ["A", target.ref])
        self.reject(game, "D", command)
        self.reject(game, "A", {**command, "targets": [target.ref, "A"]})
        for principal in ("pilot:B", "pilot:C", "pilot:D", "spectator"):
            packet = json.dumps(game.packet(principal, full=True))
            self.assertNotIn(offer["id"], packet)
            if principal != "pilot:D":
                self.assertNotIn(secret.ref, packet)
        self.assertNotIn(secret.ref, json.dumps(game.packet("pilot:A", full=True)))
        self.receive(game, "A", command)
        self.cast_for(game, "B", seize, [commander.ref])
        self.resolve_top(game)
        self.assertEqual("B", game.state.cards[commander.object_id].controller)
        self.assertEqual([self.tokens, self.damage], game.state.stack[-1].modes)
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(1, len(self.warriors(game)))
        self.assertEqual(2, game.state.cards[target.object_id].marked_damage)
        self.replay(game)

    def test_mode_lock_survives_the_commander_funding_the_cast(self):
        game, spell, commander = self.scene(60820113, commander="A")
        aura = self.add(game.engine, "Minimus Containment", zone="hand")
        target_creature = self.add(game.engine, "Shivan Dragon", seat="B")
        other = self.add(game.engine, "Grizzly Bears")
        self.start(game, aura, target_creature, other, mana={"C": 4, "W": 1})
        self.cast_for(game, "A", aura, [commander.ref], reserve={"C": 2})
        self.resolve_top(game)
        self.assertEqual(({"artifact"}, {"treasure"}), game.engine._effective_type_parts(commander)[:2])
        offer = self.cast_offer(game, spell)
        self.assertEqual(2, offer["target_schema"]["max_modes"])
        command = self.mode_command(offer, [self.tokens, self.damage], ["B", target_creature.ref],
                                    pay="manual", mana=[{"source": commander.ref, "bundle": {"W": 1}}],
                                    payment={"C": 2, "W": 1})
        self.receive(game, "A", command)
        self.assertEqual([self.tokens, self.damage], game.state.stack[-1].modes)
        self.assertNotEqual("battlefield", game.state.cards[commander.object_id].zone)
        if game.state.pending_decision.kind == "state.commander_zone":
            self.receive(game, "A", {"action_id": "remain", "choice": "remain"})
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(1, len(self.warriors(game)))
        self.assertEqual(2, game.state.cards[target_creature.object_id].marked_damage)
        self.replay(game)

    def test_each_illegal_target_only_skips_its_own_mode_and_both_illegal_fizzle(self):
        for case in ("creature", "player", "both"):
            with self.subTest(case=case):
                game, spell, _ = self.scene(60820114 + len(case), commander="A")
                target = self.add(game.engine, "Shivan Dragon", seat="C" if case == "both" else "B")
                model = self.add(game.engine, "Grizzly Bears", seat="C", ref="target-player-body")
                if case == "creature":
                    bounce = self.add(game.engine, "Unsummon", seat="D", zone="hand")
                    self.start(game, bounce, opponents={"D": {"U": 1}})
                else:
                    self.start(game)
                offer = self.cast_offer(game, spell)
                self.receive(game, "A", self.mode_command(offer, [self.tokens, self.damage], ["C", target.ref]))
                stack_ref = game.state.stack[-1].ref
                if case == "creature":
                    self.cast_for(game, "D", bounce, [target.ref])
                    self.resolve_top(game)
                else:
                    self.priority(game, "C")
                    self.receive(game, "C", {"action_id": "concede", "choices": {"confirm_concede": True}})
                    self.assertFalse(game.state.players["C"].in_game)
                game = self.replay(game, load=True)
                self.assertIsNone(self.resolve(game))
                self.assertEqual(1 if case == "creature" else 0, len(self.warriors(game)))
                if case == "player":
                    self.assertEqual(1, game.state.cards[target.object_id].marked_damage)
                elif case == "creature":
                    self.assertEqual("hand", game.state.cards[target.object_id].zone)
                    self.assertEqual("battlefield", game.state.cards[model.object_id].zone)
                self.assertEqual(case == "both", any(event.code == "stack.counter"
                    and event.details.get("stack") == stack_ref for event in game.state.events))
                self.replay(game)

    def test_wrong_creature_controller_mutation_is_killed_by_the_native_distinct_count(self):
        resolve = target_player_query_amounts.resolve_public_query_amount

        def count_the_caster(host, value, item, *, query_player):
            return resolve(host, value, item, query_player=item.controller)

        with patch.object(target_player_query_amounts, "resolve_public_query_amount", side_effect=count_the_caster):
            with self.assertRaisesRegex(AssertionError, "only the target's creatures"):
                game, spell, _ = self.scene(60820122)
                target = self.add(game.engine, "Shivan Dragon", seat="B")
                self.start(game, target)
                offer = self.cast_offer(game, spell)
                self.receive(game, "A", self.mode_command(offer, [self.tokens], ["B"]))
                self.assertIsNone(self.resolve(game))
                self.assertEqual(1, len(self.warriors(game)), "only the target's creatures start the token batch")

    def test_scoped_target_amount_rebases_and_its_authority_fails_closed(self):
        source = self.db.lookup(self.name, fuzzy=False)
        profile = "commander_review"
        ir = compile_oracle_card(source, capability_registry=self.registry, capability_profile=profile)
        node, = ir.faces[0].nodes
        self.assertTrue(node.exact)
        schema = node.target_schema
        printed = (self.tokens, self.damage)
        with self.assertRaisesRegex(ValueError, "printed order"):
            mode_effects(schema, tuple(reversed(printed)))
        first, second = (schema["modes"][mode] for mode in printed)
        count_after_damage = {**schema, "modes": {self.tokens: second, self.damage: first}}
        remapped = mode_effects(count_after_damage, printed)
        self.assertEqual("$target.1", remapped[1]["quantity"]["target_ref"])
        amount = target_player_creature_count_amount()
        self.assertEqual(amount, TargetPlayerQueryAmountSpec.from_dict(amount.to_dict()))
        for forged in ({**amount.to_dict(), "target_ref": "$target.01"}, {**amount.to_dict(), "target_index": 0}):
            with self.assertRaises(ValueError):
                TargetPlayerQueryAmountSpec.from_dict(forged)

        raw = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
        cap = next(row for row in raw["capabilities"] if row["id"] == TARGET_PLAYER_CREATURE_TOKENS_CAPABILITY)
        cap.update(status="blocked", blockers=["withheld target-player creature token authority"])
        registry = CapabilityRegistry(raw)
        declarations = read_evidence_document(ROOT / "platform/capability-evidence-declarations.json")
        index = build_index(registry_value=raw, declaration_source=declarations,
                            discovered_test_ids=set(discover_tests(ROOT).values()))
        registry.mark_evidence_verified(validate_capability_evidence_index(index, registry=registry))
        partial = compile_oracle_card(source, capability_registry=registry, capability_profile=profile)
        self.assertTrue(partial.material_residuals)
        leaf = source.oracle_text.splitlines()[-1].removeprefix("• ")
        self.assertEqual("public-query-damage-amount-v1", _reviewed_effect_template(leaf, card_name=self.name)[0])
